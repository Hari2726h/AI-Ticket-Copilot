"""Policy Impact Simulator. Replays already-computed ticket analyses under a proposed policy
without calling the LLM again - classification and policy are decoupled, so previewing a policy
change is just re-running deterministic code against data already in memory.
"""
from app.firewall import authorize_refund, compute_risk
from app.policy import check_rules, load_policy, load_risk_tiers


def simulate_decision(analysis, order, message, policy, tiers):
    firewall_passed, firewall_reason = authorize_refund(analysis, order, message)
    if not firewall_passed:
        return {"action": "escalate", "reason": f"firewall blocked: {firewall_reason}"}

    policy_decision = check_rules(analysis, order, policy=policy)
    risk = compute_risk(order, tiers=tiers)

    if policy_decision["action"] == "auto_resolve" and risk == "high":
        return {"action": "escalate", "reason": "requires human approval (simulated)"}

    return {**policy_decision, "risk": risk}


def simulate_policy_change(tickets_with_context, proposed_policy, proposed_tiers):
    """tickets_with_context: list of {ticket_id, message, analysis, order} dicts - the same
    analysis/order objects the real pipeline already computed for each ticket."""
    current_policy = load_policy()
    current_tiers = load_risk_tiers()

    changed = []
    auto_current = 0
    auto_proposed = 0

    for t in tickets_with_context:
        current = simulate_decision(t["analysis"], t["order"], t["message"], current_policy, current_tiers)
        proposed = simulate_decision(t["analysis"], t["order"], t["message"], proposed_policy, proposed_tiers)

        if current["action"] == "auto_resolve":
            auto_current += 1
        if proposed["action"] == "auto_resolve":
            auto_proposed += 1

        if current["action"] != proposed["action"]:
            changed.append({
                "ticket_id": t["ticket_id"],
                "message": t["message"],
                "current_action": current["action"],
                "proposed_action": proposed["action"],
            })

    return {
        "total": len(tickets_with_context),
        "auto_current": auto_current,
        "auto_proposed": auto_proposed,
        "changed_count": len(changed),
        "changed": changed,
        "newly_auto_resolved": [c for c in changed if c["proposed_action"] == "auto_resolve"],
        "newly_escalated": [c for c in changed if c["proposed_action"] == "escalate"],
    }
