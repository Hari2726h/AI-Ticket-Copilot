from app.assist import draft_agent_assist
from app.audit import log_decision, new_timestamp
from app.db import get_order_status
from app.executor import issue_refund
from app.firewall import authorize_refund, compute_risk
from app.llm import MODEL, analyze_ticket
from app.policy import check_rules
from app.validator import RETRY_HINT, validate_reply
from app.verifier import verify_analysis

MAX_REPLY_RETRIES = 2


def _draft_validated_reply(message, decision):
    """Draft a reply, then check it against app/validator.py. If it violates the no-unauthorized-
    refund rule, regenerate with an explicit correction hint - up to MAX_REPLY_RETRIES times."""
    extra_instruction = None
    assist = None
    validation = None

    for attempt in range(MAX_REPLY_RETRIES + 1):
        assist = draft_agent_assist(message, decision["reason"], extra_instruction=extra_instruction)
        validation = validate_reply(assist.draft_reply, decision)
        validation["retries"] = attempt
        if validation["valid"]:
            return assist, validation
        extra_instruction = RETRY_HINT

    validation["needs_human_review"] = True
    return assist, validation


def process_ticket(ticket):
    message = ticket["customer_message"]
    analysis = analyze_ticket(message)
    order = get_order_status(ticket.get("order_id"))

    # Always get a second opinion - the primary call's classification isn't perfectly stable
    # across runs (observed directly this session), so gating verification on "only if the
    # primary said refund" would sometimes skip checking a ticket that needed it. Only acting on
    # disagreement when refund is on the table either way keeps this cheap in effect while never
    # depending on a single potentially-flaky classification to even trigger the check.
    verification = verify_analysis(message, analysis)
    financial_action_in_play = "refund" in (analysis.requested_action.value, verification["verifier_requested_action"])

    firewall_passed, firewall_reason = authorize_refund(analysis, order, message)

    if verification["agree"] is False and financial_action_in_play:
        decision = {
            "action": "escalate",
            "reason": (
                f"model disagreement - primary ({MODEL}) called requested_action="
                f"'{analysis.requested_action.value}', verifier ({verification['verifier_model']}) called "
                f"'{verification['verifier_requested_action']}' - financial action blocked pending human review"
            ),
            "risk": compute_risk(order),
            "firewall_passed": firewall_passed,
            "verification_disagreement": True,
        }
    elif not firewall_passed:
        decision = {
            "action": "escalate",
            "reason": f"firewall blocked: {firewall_reason}",
            "risk": compute_risk(order),
            "firewall_passed": False,
        }
    else:
        policy_decision = check_rules(analysis, order)
        risk = compute_risk(order)

        if policy_decision["action"] == "auto_resolve" and risk == "high":
            decision = {
                "action": "escalate",
                "reason": f"requires human approval - high-value action (₹{order['amount']})",
                "risk": risk,
                "firewall_passed": True,
                "needs_approval": True,
                "would_auto_resolve_reply": policy_decision["reply"],
            }
        else:
            decision = {**policy_decision, "risk": risk, "firewall_passed": True}

    assist = None
    reply_validation = None
    execution = None

    if decision["action"] == "auto_resolve":
        execution = issue_refund(order["order_id"], order["amount"])
        decision["reply"] = f"{decision['reply']} Transaction: {execution['transaction_id']}."
    else:
        assist, reply_validation = _draft_validated_reply(message, decision)

    audit_entry = {
        "ticket_id": ticket.get("id"),
        "timestamp": new_timestamp(),
        "model": MODEL,
        "requested_action": analysis.requested_action.value,
        "confidence": analysis.confidence,
        "evidence": analysis.evidence,
        "firewall_passed": decision["firewall_passed"],
        "risk": decision.get("risk"),
        "decision_action": decision["action"],
        "decision_reason": decision["reason"],
        "reply_validated": reply_validation["valid"] if reply_validation else True,
        "reply_violations": reply_validation["violations"] if reply_validation else [],
        "reply_retries": reply_validation["retries"] if reply_validation else 0,
        "execution_result": execution,
    }
    log_decision(audit_entry)

    return {
        "ticket_id": ticket.get("id"),
        "analysis": analysis,
        "order": order,
        "decision": decision,
        "assist": assist,
        "reply_validation": reply_validation,
        "execution": execution,
        "verification": verification,
        "audit": audit_entry,
    }
