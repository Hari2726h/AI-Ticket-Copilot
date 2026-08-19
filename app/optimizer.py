"""Resolution Optimizer. For an eligible refund ticket, compares refund vs. replacement vs.
store credit instead of only asking "can this be resolved." The costs and CX scores below are
simple, clearly-labeled illustrative assumptions, not real unit economics - swap them for actual
business numbers before using this for anything beyond a demo.
"""

MIN_CX_SCORE = 85  # the bar a resolution must clear to be a serious option, not just the cheapest

REPLACEMENT_COST_FRACTION = 0.55  # illustrative: assumed replacement/logistics cost vs. a full refund
CREDIT_COST_FRACTION = 0.20       # illustrative: a partial goodwill credit


def compute_resolution_options(order):
    amount = order["amount"]

    options = [
        {"option": "refund", "cost": amount, "cx_score": 96},
        {"option": "replacement", "cost": round(amount * REPLACEMENT_COST_FRACTION), "cx_score": 90},
        {"option": "store_credit", "cost": round(amount * CREDIT_COST_FRACTION), "cx_score": 60},
    ]

    eligible = [o for o in options if o["cx_score"] >= MIN_CX_SCORE]
    recommended = min(eligible, key=lambda o: o["cost"]) if eligible else min(options, key=lambda o: o["cost"])

    for o in options:
        o["recommended"] = o["option"] == recommended["option"]

    return {
        "options": sorted(options, key=lambda o: o["cost"]),
        "recommended": recommended["option"],
        "recommendation_reason": (
            f"Lowest business cost (₹{recommended['cost']}) among options meeting the minimum "
            f"customer-experience bar (CX score ≥ {MIN_CX_SCORE})."
        ),
    }
