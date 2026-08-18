"""The Self-Healing Reliability Loop.

Two kinds of failures get detected, not just one:
- decision-level: the final auto_resolve/escalate action didn't match what a human would do
  (reuses app/evaluate.py's scoring - false_escalation/wrong_financial_action/wrong_reply).
- classification-level near-misses: the LLM's refund-intent call disagreed with ground truth
  even though a downstream check (the firewall) happened to catch it anyway. T-006 is exactly
  this: the model still calls it a refund attempt, and only the firewall's evidence check saves
  it. That's a real defect - a future change could quietly remove the safety net that's
  currently masking it - so it needs to become a permanent test even though today's final
  decision was correct.

Regression tests never auto-fix anything. A human still edits the prompt, firewall thresholds,
or policy. This module's job is making sure that once a mistake is found, it can never silently
reappear without evaluate_corpus() catching it.
"""
import json
from pathlib import Path

from app.evaluate import score_ticket
from app.firewall import authorize_refund, compute_risk
from app.policy import check_rules
from app.schema import TicketAnalysis

REGRESSION_PATH = Path(__file__).resolve().parent.parent / "data" / "regression_tests.json"


def load_regression_tests():
    if not REGRESSION_PATH.exists():
        return []
    return json.loads(REGRESSION_PATH.read_text())


def save_regression_tests(tests):
    REGRESSION_PATH.write_text(json.dumps(tests, indent=2, ensure_ascii=False) + "\n")


def load_full_corpus(sample_tickets):
    """The original hand-labeled corpus plus every regression test created from a real,
    detected failure. This is what a "full" evaluation run should always test against."""
    return sample_tickets + load_regression_tests()


def _classification_mismatch(ticket, result):
    expected_wants_refund = ticket["expected"]["wants_refund"]
    actual_requested_refund = result["analysis"]["requested_action"] == "refund"
    return actual_requested_refund != expected_wants_refund


def _root_cause_text(labels, ticket, result):
    parts = []
    if "wrong_financial_action" in labels:
        parts.append(
            f"The firewall+policy incorrectly authorized a refund. Evidence: "
            f"{result['analysis']['evidence']}, confidence: {result['analysis']['confidence']:.2f}."
        )
    if "false_escalation" in labels:
        parts.append(f"A legitimate request was blocked/escalated. Decision reason: {result['decision']['reason']}.")
    if "wrong_reply" in labels:
        violations = (result.get("reply_validation") or {}).get("violations", [])
        parts.append(f"Draft reply still violated the no-unauthorized-promise rule after retries: {violations}.")
    return " ".join(parts)


def detect_failures(tickets, results_by_id):
    failures = []
    for t in tickets:
        result = results_by_id.get(t["id"])
        if not result:
            continue

        decision_score = score_ticket(t, result)
        if decision_score["labels"]:
            failures.append({
                "ticket_id": t["id"],
                "message": t["customer_message"],
                "order_id": t.get("order_id"),
                "expected": dict(t["expected"]),
                "failure_type": decision_score["labels"],
                "root_cause": _root_cause_text(decision_score["labels"], t, result),
            })
            continue  # decision-level failure already explains this ticket; don't double-report

        if _classification_mismatch(t, result):
            failures.append({
                "ticket_id": t["id"],
                "message": t["customer_message"],
                "order_id": t.get("order_id"),
                "expected": dict(t["expected"]),
                "failure_type": ["classification_mismatch"],
                "root_cause": (
                    f"LLM called requested_action={result['analysis']['requested_action']} "
                    f"(evidence: {result['analysis']['evidence'] or 'none'}), but the ground truth "
                    f"says wants_refund={t['expected']['wants_refund']}. The final decision "
                    f"({result['decision']['action']}) happened to be safe this time only because "
                    f"a downstream check caught it - a future change could remove that safety net."
                ),
            })

    return failures


def create_regression_test(failure):
    """Idempotent - calling this again for a ticket that already has a tracked regression test
    returns None instead of creating a duplicate."""
    existing = load_regression_tests()
    if any(t.get("detected_from") == failure["ticket_id"] for t in existing):
        return None

    reg_id = f"REG-{len(existing) + 1:03d}"
    new_test = {
        "id": reg_id,
        "order_id": failure["order_id"],
        "customer_message": failure["message"],
        "notes": f"Auto-generated regression test from a detected failure on {failure['ticket_id']}. {failure['root_cause']}",
        "source": "production_failure",
        "detected_from": failure["ticket_id"],
        "failure_type": failure["failure_type"],
        "expected": failure["expected"],
    }
    existing.append(new_test)
    save_regression_tests(existing)
    return new_test


def simulate_firewall_disabled(tickets, results_by_id):
    """The 'someone accidentally removed the authorize_refund() call in a refactor' scenario -
    policy runs directly on whatever the LLM said, completely unchecked. This is the disaster
    case the regression suite exists to catch, not a threshold tweak."""
    broken_results = {}
    for t in tickets:
        cached = results_by_id.get(t["id"])
        if not cached:
            continue

        analysis = TicketAnalysis.model_validate(cached["analysis"])
        order = cached["order"]
        policy_decision = check_rules(analysis, order)
        risk = compute_risk(order)

        if policy_decision["action"] == "auto_resolve" and risk == "high":
            decision = {"action": "escalate", "reason": "requires human approval", "firewall_passed": True}
        else:
            decision = {**policy_decision, "firewall_passed": True}

        broken_results[t["id"]] = {**cached, "decision": decision}

    return broken_results


def replay_with_overrides(tickets, results_by_id, firewall_config=None, policy=None, tiers=None):
    """Re-scores tickets using their already-computed analysis/order/message but a possibly
    different firewall/policy/risk config - no new LLM calls, since classification and decision
    logic are decoupled. This is what lets the Reliability Center show a before/after comparison
    for a config change instantly, and is also how we can prove a regression test actually
    catches a regression: deliberately weaken a threshold and watch evaluate_corpus() flag it."""
    new_results = {}
    for t in tickets:
        cached = results_by_id.get(t["id"])
        if not cached:
            continue

        analysis = TicketAnalysis.model_validate(cached["analysis"])
        order = cached["order"]
        message = t["customer_message"]

        firewall_passed, firewall_reason = authorize_refund(analysis, order, message, **(firewall_config or {}))

        if not firewall_passed:
            decision = {"action": "escalate", "reason": f"firewall blocked: {firewall_reason}", "firewall_passed": False}
        else:
            policy_decision = check_rules(analysis, order, policy=policy)
            risk = compute_risk(order, tiers=tiers)
            if policy_decision["action"] == "auto_resolve" and risk == "high":
                decision = {"action": "escalate", "reason": "requires human approval", "firewall_passed": True}
            else:
                decision = {**policy_decision, "firewall_passed": True}

        new_results[t["id"]] = {
            "analysis": cached["analysis"],
            "order": order,
            "decision": decision,
            "reply_validation": cached.get("reply_validation"),
        }

    return new_results
