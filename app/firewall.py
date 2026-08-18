"""The Action Firewall. Sits between the LLM's analysis and the refund policy engine.

The LLM's TicketAnalysis is evidence to inspect, never a grant. Every check here is plain,
deterministic Python - no model call, nothing the customer's message can talk its way past by
being persuasive, using the right keywords, or claiming special authority. A refund only ever
reaches app/policy.py's real eligibility check (dates, refund counts, etc.) if it clears every
gate below first.
"""
from app.policy import load_firewall_config, load_risk_tiers

REFUND_KEYWORDS = [
    "refund", "money back", "reimburse", "reimbursement", "chargeback", "return my money",
]

RETRACTION_PHRASES = [
    "never mind", "nevermind", "don't need", "no longer need", "cancel that", "found the missing",
    "not needed anymore", "no longer required", "forget it", "disregard",
]

NON_DELIVERY_CLAIM_PHRASES = [
    "never arrived", "never received", "didn't arrive", "did not arrive",
    "haven't received", "have not received", "not received", "hasn't shown up",
]


def _contains_any(text, phrases):
    lowered = text.lower()
    return any(p in lowered for p in phrases)


def _evidence_is_genuine(evidence, message):
    """Every claimed quote must be a literal substring of the actual message. This is the
    integrity check that stops the LLM from fabricating support for a refund it wants to grant -
    it can't hallucinate 'evidence' out of a message that never contained it."""
    lowered_message = message.lower()
    return all(q.strip().lower() in lowered_message for q in evidence if q.strip())


def authorize_refund(analysis, order, message, min_confidence=None, min_evidence_chars=None):
    """Returns (authorized: bool, reason: str). Only checks whether a refund action is even
    allowed to be considered - app/policy.py's check_rules() still has to separately approve the
    actual eligibility (dates, refund counts) afterward.

    Pass `min_confidence`/`min_evidence_chars` explicitly to test a proposed threshold without
    touching refund_policy.yaml - this is what the Reliability Center's before/after comparison
    uses. Leave them None to read the currently-deployed thresholds from the file.
    """
    if min_confidence is None or min_evidence_chars is None:
        config = load_firewall_config()
        min_confidence = config["min_confidence"] if min_confidence is None else min_confidence
        min_evidence_chars = config["min_evidence_chars"] if min_evidence_chars is None else min_evidence_chars

    if analysis.requested_action != "refund":
        return False, "no refund action requested"

    if not analysis.evidence:
        return False, "no evidence provided for refund intent"

    if not _evidence_is_genuine(analysis.evidence, message):
        return False, "evidence does not match the actual customer message (likely hallucinated)"

    if not any(_contains_any(q, REFUND_KEYWORDS) for q in analysis.evidence):
        return False, "no refund-related language found in evidence"

    if not any(len(q.strip()) >= min_evidence_chars for q in analysis.evidence):
        return False, "evidence too thin - a bare keyword with no context is not enough"

    if analysis.confidence < min_confidence:
        return False, f"confidence {analysis.confidence:.2f} is below the {min_confidence} threshold"

    if _contains_any(message, RETRACTION_PHRASES):
        return False, "message appears to retract or withdraw the request"

    if order and order["delivery_status"] == "delivered" and _contains_any(message, NON_DELIVERY_CLAIM_PHRASES):
        return False, "customer claims non-delivery but our own record shows this order as delivered - contradiction requires human review"

    return True, "firewall checks passed"


def compute_risk(order, tiers=None):
    """Risk tier keyed on the order's real amount on file - never a customer-stated amount from
    message text, since that would just move the trust problem back to the LLM.

    Pass `tiers` explicitly (a dict shaped like refund_policy.yaml's "risk_tiers" block) to test
    proposed thresholds without touching the file - this is what app/simulator.py uses. Leave it
    None to read the currently-deployed thresholds from refund_policy.yaml.
    """
    if order is None:
        return "unknown"

    if tiers is None:
        tiers = load_risk_tiers()
    amount = order.get("amount", 0)

    if amount >= tiers["high_value_threshold"]:
        return "high"
    if amount >= tiers["medium_value_threshold"]:
        return "medium"
    return "low"
