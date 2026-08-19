"""Adaptive Autonomy Engine. Replaces the old binary "is the amount above the high-value
threshold" gate with a continuous 0-100 Resolution Trust Score, built entirely from signals the
pipeline already computes elsewhere - model confidence, evidence quality, the Safety Gauntlet's
own contradiction check, how comfortably the order clears refund-policy eligibility, prior-refund
history, and the amount relative to the deployed risk tiers. No new LLM calls, no new data.

Only ever evaluated for a ticket that has already cleared the Safety Gauntlet (app/firewall.py)
and the refund policy's eligibility check (app/policy.py's check_rules()) - a low trust score
routes an already-eligible refund to a human, it never overrides ineligibility or a failed
gauntlet critic. Those remain hard, non-negotiable gates.
"""
from app.policy import load_policy, load_risk_tiers

AUTO_THRESHOLD = 80
APPROVAL_THRESHOLD = 50

WEIGHTS = {
    "confidence": 0.20,
    "evidence_quality": 0.20,
    "contradiction_free": 0.15,
    "policy_fit": 0.15,
    "refund_history": 0.10,
    "amount_reversibility": 0.20,
}

# A refund is the least reversible action this system takes (money already moved), so amount is
# weighted as heavily as confidence/evidence - a bigger mistake should need more trust to risk.
MIN_EVIDENCE_CHARS_REFERENCE = 15


def _evidence_quality_score(analysis):
    """Rewards a longer, more substantial quote and a second corroborating one - not just
    clearing the firewall's minimum-length bar, but how far past it."""
    if not analysis.evidence:
        return 0.0
    longest = max(len(q.strip()) for q in analysis.evidence)
    length_score = min(100.0, (longest / (MIN_EVIDENCE_CHARS_REFERENCE * 3)) * 100)
    corroboration_bonus = min(20.0, (len(analysis.evidence) - 1) * 10)
    return min(100.0, length_score * 0.8 + corroboration_bonus)


def _policy_fit_score(order, policy):
    """How comfortably the order clears eligibility, not just whether it does - an order 1 day
    past the non-delivery grace period scores lower than one 20 days past it."""
    if order is None:
        return 0.0
    if order["delivery_status"] == "delivered":
        margin, span = policy["window_days"] - order["days_since_order"], policy["window_days"]
    else:
        margin, span = order["days_since_order"] - policy["non_delivery_grace_days"], policy["non_delivery_grace_days"]
    if span <= 0:
        return 50.0
    return max(0.0, min(100.0, 50 + (margin / span) * 50))


def _refund_history_score(order, policy):
    if order is None:
        return 0.0
    max_refunds = max(policy["max_prior_refunds"], 1)
    return max(0.0, 100 - (order["refund_count"] / max_refunds) * 100)


def _amount_score(order, tiers):
    """Scaled against the deployed high_value_threshold, so raising or lowering that threshold in
    Policy Studio genuinely changes how much trust an autonomous action needs to clear - the same
    lever, expressed as a smooth curve instead of a hard cutoff."""
    if order is None:
        return 0.0
    amount = order.get("amount", 0)
    high = tiers["high_value_threshold"]
    if amount <= 0:
        return 100.0
    if amount >= high:
        return max(0.0, 20 - min(20.0, (amount - high) / high * 20))
    return 100 - (amount / high) * 80


def compute_trust_score(analysis, order, message, gauntlet_report, policy=None, tiers=None):
    """Returns {"score": float 0-100, "level": "auto"|"approval"|"human_only", "breakdown": {...}}.

    `gauntlet_report` is the dict returned by app/firewall.py's run_gauntlet() for this same
    ticket - reused here rather than re-derived, since the gauntlet already did the contradiction
    check this score partly reads.
    """
    policy = policy or load_policy()
    tiers = tiers or load_risk_tiers()

    policy_critic_passed = gauntlet_report.get("critics", {}).get("policy", {}).get("passed", True)

    breakdown = {
        "confidence": round(analysis.confidence * 100, 1),
        "evidence_quality": round(_evidence_quality_score(analysis), 1),
        "contradiction_free": 100.0 if policy_critic_passed else 0.0,
        "policy_fit": round(_policy_fit_score(order, policy), 1),
        "refund_history": round(_refund_history_score(order, policy), 1),
        "amount_reversibility": round(_amount_score(order, tiers), 1),
    }
    score = round(sum(breakdown[k] * WEIGHTS[k] for k in WEIGHTS), 1)

    if score >= AUTO_THRESHOLD:
        level = "auto"
    elif score >= APPROVAL_THRESHOLD:
        level = "approval"
    else:
        level = "human_only"

    return {"score": score, "level": level, "breakdown": breakdown}
