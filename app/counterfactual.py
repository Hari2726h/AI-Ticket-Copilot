"""Counterfactual Explainer. For a ticket currently blocked by policy (not the firewall), finds
the smallest single-parameter policy change that would flip the decision to auto_resolve. Reuses
app/simulator.py's simulate_decision() - no new LLM calls, since classification and policy are
already decoupled elsewhere in this project.

Answers "what's the minimum thing that would have to change for a different outcome" - not just
"why did this happen." A blocked-by-firewall ticket has no policy-level counterfactual - the
problem there is what the LLM extracted, not a policy threshold, and this says so plainly rather
than fabricating one.
"""
from app.policy import load_policy, load_risk_tiers
from app.simulator import simulate_decision

# (param, which config dict, step size, max steps to search in each direction)
SWEEP_PARAMS = [
    ("window_days", "policy", 1, 90),
    ("non_delivery_grace_days", "policy", 1, 60),
    ("max_prior_refunds", "policy", 1, 10),
    ("high_value_threshold", "tiers", 500, 200),
]


def _sweep_param(analysis, order, message, base_policy, base_tiers, param, config_name, step, max_steps):
    current_value = (base_policy if config_name == "policy" else base_tiers)[param]

    for n in range(1, max_steps + 1):
        for candidate in (current_value + n * step, current_value - n * step):
            if candidate < 0:
                continue
            trial_policy = dict(base_policy)
            trial_tiers = dict(base_tiers)
            (trial_policy if config_name == "policy" else trial_tiers)[param] = candidate

            result = simulate_decision(analysis, order, message, trial_policy, trial_tiers)
            if result["action"] == "auto_resolve":
                return candidate, n * step

    return None, None


def explain_counterfactual(analysis, order, message, current_decision):
    """Returns None if the ticket is already auto-resolving (nothing to explain). Otherwise a
    dict with `possible` - True with the minimal single-parameter change found, or False with a
    plain-language reason why no policy change would help."""
    if current_decision["action"] == "auto_resolve":
        return None

    if not current_decision.get("firewall_passed"):
        return {
            "possible": False,
            "reason": "Blocked by the firewall itself (evidence, confidence, or a contradiction "
                      "check), not by policy eligibility - no policy threshold change can fix "
                      "this. The issue is what the LLM extracted, not where the policy line sits.",
        }

    base_policy = load_policy()
    base_tiers = load_risk_tiers()

    best = None
    for param, config_name, step, max_steps in SWEEP_PARAMS:
        new_value, change_size = _sweep_param(
            analysis, order, message, base_policy, base_tiers, param, config_name, step, max_steps
        )
        if new_value is not None and (best is None or change_size < best["change_size"]):
            best = {
                "param": param,
                "current_value": (base_policy if config_name == "policy" else base_tiers)[param],
                "new_value": new_value,
                "change_size": change_size,
            }

    if best is None:
        return {
            "possible": False,
            "reason": "No single-parameter change within the tested ranges would flip this "
                      "decision - it would take a combination of changes, or the underlying "
                      "eligibility issue isn't threshold-based (e.g. an actual contradiction).",
        }

    return {
        "possible": True,
        "param": best["param"],
        "current_value": best["current_value"],
        "new_value": best["new_value"],
    }
