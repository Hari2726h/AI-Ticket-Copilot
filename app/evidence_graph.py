"""Evidence Graph. Renders the same data the Decision Trace already computes - the customer's
claim, the real order record, the Safety Gauntlet's three critic verdicts, and the final decision
- as a small DOT graph instead of a JSON dump. Pure presentation: no new analysis, no new checks,
nothing here decides anything that app/firewall.py and app/policy.py haven't already decided.
"""

MAX_LABEL_CHARS = 60


def _esc(value):
    """DOT label text: escape backslashes/quotes, collapse newlines, and truncate so a long
    evidence quote or decision reason can't blow up the node's box. Unwraps enum members to
    their `.value` first - str(SomeStrEnum.member) renders as "SomeStrEnum.member", not the
    plain value, even though the member is itself a str subclass."""
    value = getattr(value, "value", value)
    text = str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
    if len(text) > MAX_LABEL_CHARS:
        text = text[: MAX_LABEL_CHARS - 1] + "…"
    return text


def _critic_node(lines, node_id, label, verdict):
    passed = verdict.get("passed", True)
    color = "#c6f6d5" if passed else "#fed7d7"
    mark = "PASS" if passed else "FAIL"
    lines.append(
        f'{node_id} [label="{label}\\n{mark}\\n{_esc(verdict.get("reason", ""))}", fillcolor="{color}"];'
    )


def build_evidence_graph_dot(analysis, order, gauntlet, decision):
    """analysis: the dumped TicketAnalysis dict. order: the dict from get_order_status() or None.
    gauntlet: the dict from app/firewall.py's run_gauntlet(). decision: process_ticket()'s
    decision dict. Returns a DOT source string for st.graphviz_chart().
    """
    lines = [
        "digraph G {",
        "rankdir=TB;",
        'node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=11];',
        'edge [color="#718096"];',
    ]

    evidence = analysis.get("evidence") or []
    evidence_text = "\\n".join(f'\\"{_esc(q)}\\"' for q in evidence) if evidence else "(none quoted)"
    claim_label = (
        f"Customer claim\\nrequested_action={_esc(analysis.get('requested_action'))}\\n"
        f"confidence={analysis.get('confidence', 0):.2f}\\nevidence: {evidence_text}"
    )
    lines.append(f'claim [label="{claim_label}", fillcolor="#e6f0ff"];')

    if order:
        order_label = (
            f"Order {_esc(order.get('order_id'))}\\nstatus={_esc(order.get('delivery_status'))}\\n"
            f"days_since_order={order.get('days_since_order')}\\namount=₹{order.get('amount')}\\n"
            f"prior_refunds={order.get('refund_count')}"
        )
    else:
        order_label = "No order on file for this ticket"
    lines.append(f'order [label="{order_label}", fillcolor="#e6f0ff"];')

    critics = gauntlet.get("critics") if gauntlet and gauntlet.get("applicable") else None
    if critics:
        _critic_node(lines, "evidence_critic", "Evidence Critic", critics["evidence"])
        _critic_node(lines, "security_critic", "Security Critic", critics["security"])
        _critic_node(lines, "policy_critic", "Policy Critic", critics["policy"])
        lines += [
            "claim -> evidence_critic;",
            "claim -> security_critic;",
            "order -> policy_critic;",
            "claim -> policy_critic;",
        ]
        gate_nodes = ["evidence_critic", "security_critic", "policy_critic"]
    else:
        lines.append(
            'gauntlet_na [label="Safety Gauntlet: not applicable\\nno refund action requested", '
            'fillcolor="#e2e8f0"];'
        )
        lines.append("claim -> gauntlet_na;")
        gate_nodes = ["gauntlet_na"]

    if decision.get("verification_disagreement") or not decision.get("firewall_passed", True):
        verdict_color = "#e53e3e"
    elif decision["action"] == "auto_resolve":
        verdict_color = "#38a169"
    elif decision.get("needs_approval"):
        verdict_color = "#dd6b20"
    else:
        verdict_color = "#a0aec0"

    verdict_label = f"VERDICT: {decision['action'].upper()}\\n{_esc(decision.get('reason', ''))}"
    lines.append(f'verdict [label="{verdict_label}", fillcolor="{verdict_color}", fontcolor="white"];')

    for node in gate_nodes:
        lines.append(f"{node} -> verdict;")
    if not critics:
        lines.append("order -> verdict;")

    lines.append("}")
    return "\n".join(lines)
