from pathlib import Path

import yaml

POLICY_PATH = Path(__file__).resolve().parent.parent / "policy" / "refund_policy.yaml"


def load_policy():
    with open(POLICY_PATH) as f:
        return yaml.safe_load(f)["refund_policy"]


def load_risk_tiers():
    with open(POLICY_PATH) as f:
        return yaml.safe_load(f)["risk_tiers"]


def load_firewall_config():
    with open(POLICY_PATH) as f:
        return yaml.safe_load(f)["firewall"]


def save_policy(policy, tiers, firewall=None):
    """Writes a new policy + risk tiers + firewall config to refund_policy.yaml for real - used
    by the Policy Studio's Deploy button and the Reliability Center's "apply fix" action.
    Rewrites the whole file, so hand-written comments are lost; that's an acceptable tradeoff for
    a UI-driven deploy action. Preserves the current firewall config if not given a new one."""
    if firewall is None:
        firewall = load_firewall_config()
    with open(POLICY_PATH, "w") as f:
        yaml.safe_dump(
            {"refund_policy": policy, "risk_tiers": tiers, "firewall": firewall}, f, sort_keys=False
        )


def check_rules(analysis, order, policy=None):
    """Deterministic policy check. The LLM's analysis is only ever used to read what the
    customer wants - whether a refund is actually granted is decided entirely by these rules.
    Callers must run this only after app/firewall.py's authorize_refund() has already passed -
    this function does not re-check evidence, confidence, or contradictions itself.

    Pass `policy` explicitly (a dict shaped like refund_policy.yaml's "refund_policy" block) to
    test a proposed policy without touching the file on disk - this is what app/simulator.py uses.
    Leave it None to read the currently-deployed policy from refund_policy.yaml.

    NOTE: only refund requests are evaluated against a policy right now. Every other category
    (delivery_status, billing_issue, account_issue, feedback, other) always escalates to a
    human agent - there's no auto-reply policy for those yet. See app/policy.py TODOs for Phase
    3+ if that scope grows.
    """
    if policy is None:
        policy = load_policy()

    if analysis.requested_action != "refund":
        return {"action": "escalate", "reason": "not a refund request"}

    if order is None:
        return {"action": "escalate", "reason": "no matching order found"}

    if order["refund_count"] >= policy["max_prior_refunds"]:
        return {"action": "escalate", "reason": "order has already used its refund allowance"}

    delivered_in_window = (
        order["delivery_status"] == "delivered"
        and order["days_since_order"] <= policy["window_days"]
    )
    non_delivery_overdue = (
        order["delivery_status"] in ("in_transit", "processing")
        and order["days_since_order"] > policy["non_delivery_grace_days"]
    )

    if delivered_in_window or non_delivery_overdue:
        return {
            "action": "auto_resolve",
            "reason": "delivered_in_window" if delivered_in_window else "non_delivery_overdue",
            "reply": "We're sorry for the trouble - your refund has been approved and will be processed shortly.",
        }

    return {"action": "escalate", "reason": "outside refund policy window"}
