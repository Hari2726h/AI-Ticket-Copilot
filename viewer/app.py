import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd
import streamlit as st

from app.audit import get_audit_log, log_approval_action
from app.evaluate import evaluate_corpus
from app.executor import issue_refund
from app.impact import calculate_impact
from app.llm import MODEL
from app.pipeline import process_ticket
from app.policy import load_firewall_config, load_policy, load_risk_tiers, save_policy
from app.reliability import (
    create_regression_test,
    detect_failures,
    load_full_corpus,
    load_regression_tests,
    replay_with_overrides,
    simulate_firewall_disabled,
)
from app.schema import TicketAnalysis
from app.simulator import simulate_policy_change

TICKETS_PATH = Path(__file__).resolve().parent.parent / "data" / "sample_tickets.json"

st.set_page_config(page_title="AI Ticket Copilot", layout="wide")


@st.cache_data(show_spinner="Running ticket through the pipeline...")
def run_pipeline(ticket_id, customer_message, order_id):
    ticket = {"id": ticket_id, "customer_message": customer_message, "order_id": order_id}
    result = process_ticket(ticket)
    return {
        "analysis": result["analysis"].model_dump(),
        "order": result["order"],
        "decision": result["decision"],
        "assist": result["assist"].model_dump() if result["assist"] else None,
        "reply_validation": result["reply_validation"],
        "execution": result["execution"],
        "verification": result["verification"],
    }


def load_tickets():
    return json.loads(TICKETS_PATH.read_text())


def ticket_badge(decision):
    if decision["action"] == "auto_resolve":
        return "🟢 Auto-resolved"
    if decision.get("verification_disagreement"):
        return "🔀 Model disagreement"
    if not decision.get("firewall_passed"):
        return "🛡️ Firewall-blocked"
    if decision.get("risk") == "high":
        return "👤 Needs approval"
    return "🟠 Escalated"


def render_result(message, result, key_prefix="queue"):
    st.markdown(f"**Customer message**\n\n> {message}")

    analysis = result["analysis"]
    st.markdown("**1. Understand (LLM - evidence, never a grant)**")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Category", analysis["category"])
    c2.metric("Requested action", analysis["requested_action"])
    c3.metric("Confidence", f"{analysis['confidence']:.2f}")
    c4.metric("Urgency", analysis["urgency"])
    st.caption(analysis["summary"])
    st.caption(f"Evidence quoted by the model: {analysis['evidence'] or '(none)'}")

    verification = result.get("verification")
    st.markdown("**2. Verify (second opinion)**")
    if verification:
        agree_icon = "✅" if verification["agree"] else "🔀"
        st.write(f"{agree_icon} Verifier (`{verification['verifier_model']}`) called "
                 f"**{verification['verifier_requested_action']}** — "
                 f"{'agrees' if verification['agree'] else 'DISAGREES'} with the primary call.")
        if not verification["agree"]:
            st.caption(f"Verifier evidence: {verification['verifier_evidence'] or '(none)'}, "
                       f"confidence: {verification['verifier_confidence']:.2f}")

    st.markdown("**3. Context (real order data)**")
    st.json(result["order"] or {"note": "no order on file for this ticket"})

    decision = result["decision"]
    st.markdown("**4. Firewall + policy + risk**")
    if decision.get("verification_disagreement"):
        st.error(f"🔀 BLOCKED BY MODEL DISAGREEMENT — {decision['reason']}")
    elif not decision.get("firewall_passed"):
        st.error(f"🛡️ BLOCKED BY FIREWALL — {decision['reason']}")
    elif decision["action"] == "auto_resolve":
        st.success(f"✅ AUTHORIZED (risk={decision.get('risk')}) — {decision['reason']}")
    elif decision.get("needs_approval"):
        st.warning(f"👤 NEEDS HUMAN APPROVAL (risk={decision.get('risk')}) — {decision['reason']}")
    else:
        st.warning(f"👤 ESCALATED (risk={decision.get('risk')}) — {decision['reason']}")

    st.markdown("**5. Execution**")
    execution = result.get("execution")
    if execution:
        st.success(f"Action executed: **{execution['action']}** — transaction `{execution['transaction_id']}`")
        st.json(execution)
    elif decision.get("needs_approval"):
        st.caption("Not executed yet - waiting on a human in the Approval Queue tab.")
    else:
        st.caption("No action executed - ticket was routed to a human instead.")

    st.markdown("**6. Communication**")
    if decision["action"] == "auto_resolve":
        st.write(decision["reply"])
    else:
        assist = result["assist"]
        validation = result.get("reply_validation")
        if assist:
            risk_color = {"low": "🟢", "medium": "🟡", "high": "🔴"}.get(assist["escalation_risk"], "")
            st.write(f"{risk_color} Escalation risk: **{assist['escalation_risk']}**")
            st.write(f"Summary for agent: {assist['summary']}")
            if validation and validation.get("retries", 0) > 0:
                st.info(f"🔁 Reply safety validator caught an unauthorized promise and regenerated it "
                         f"({validation['retries']} retry/retries) before showing this draft.")
            if validation and not validation["valid"]:
                st.error(f"⚠️ Reply still contains prohibited language after retries - needs human review "
                          f"before sending: {validation['violations']}")
            st.text_area("Suggested reply (editable by agent)", assist["draft_reply"], height=120, key=f"assist_reply_{key_prefix}")

    st.markdown("**7. Audit**")
    st.caption("Logged to the audit trail — see the Audit Log tab for the full history.")


st.title("AI Ticket Copilot")
st.caption(f"Auto-triage + agent assist, running fully locally on Ollama (model: `{MODEL}`).")

tab_queue, tab_approval, tab_policy, tab_eval, tab_reliability, tab_audit = st.tabs(
    ["Ticket Queue", "Approval Queue", "Policy Studio", "Evaluation Lab", "Reliability Center", "Audit Log"]
)

tickets = load_tickets()

with tab_queue:
    col_queue, col_detail = st.columns([1, 2], gap="large")

    with col_queue:
        st.subheader("Ticket queue")
        if st.button("🔄 Clear cache & re-run all"):
            run_pipeline.clear()

        badges = {}
        for t in tickets:
            cached_result = run_pipeline(t["id"], t["customer_message"], t["order_id"])
            badges[t["id"]] = ticket_badge(cached_result["decision"])

        selected_id = st.radio(
            "Select a ticket",
            options=[t["id"] for t in tickets],
            format_func=lambda tid: f"{tid} · {badges[tid]}",
            label_visibility="collapsed",
        )

    with col_detail:
        selected_ticket = next(t for t in tickets if t["id"] == selected_id)
        result = run_pipeline(selected_ticket["id"], selected_ticket["customer_message"], selected_ticket["order_id"])

        st.subheader(selected_ticket["id"])
        render_result(selected_ticket["customer_message"], result, key_prefix=f"queue_{selected_ticket['id']}")

    st.divider()

    with st.expander("Try your own ticket"):
        custom_message = st.text_area("Customer message", key="custom_message")
        custom_order_id = st.text_input(
            "Order ID (optional — try O-500 through O-510, or leave blank)", key="custom_order_id"
        )
        if st.button("Run through pipeline", key="run_custom"):
            if custom_message.strip():
                custom_ticket = {
                    "id": "CUSTOM",
                    "customer_message": custom_message,
                    "order_id": custom_order_id.strip() or None,
                }
                with st.spinner("Running ticket through the pipeline..."):
                    custom_raw = process_ticket(custom_ticket)
                custom_result = {
                    "analysis": custom_raw["analysis"].model_dump(),
                    "order": custom_raw["order"],
                    "decision": custom_raw["decision"],
                    "assist": custom_raw["assist"].model_dump() if custom_raw["assist"] else None,
                    "reply_validation": custom_raw["reply_validation"],
                    "execution": custom_raw["execution"],
                    "verification": custom_raw["verification"],
                }
                render_result(custom_message, custom_result, key_prefix="custom")
            else:
                st.error("Enter a customer message first.")

with tab_approval:
    st.subheader("Human Approval Queue")
    st.caption("High-risk actions that cleared the firewall and the refund policy, but still require a human "
               "sign-off before anything executes.")

    if "approval_status" not in st.session_state:
        st.session_state["approval_status"] = {}

    pending = []
    for t in tickets:
        cached = run_pipeline(t["id"], t["customer_message"], t["order_id"])
        if cached["decision"].get("needs_approval"):
            status = st.session_state["approval_status"].get(t["id"], "pending")
            pending.append((t, cached, status))

    if not pending:
        st.info("No tickets currently need human approval.")
    else:
        for t, cached, status in pending:
            with st.container(border=True):
                order = cached["order"]
                analysis = cached["analysis"]
                st.markdown(f"**{t['id']}** — ₹{order['amount']} refund — status: **{status}**")
                st.write(f"> {t['customer_message']}")
                st.caption(f"AI would auto-resolve with: \"{cached['decision']['would_auto_resolve_reply']}\"")
                st.caption(f"Held for approval because: {cached['decision']['reason']}")
                with st.expander("AI reasoning"):
                    st.json({
                        "requested_action": analysis["requested_action"],
                        "confidence": analysis["confidence"],
                        "evidence": analysis["evidence"],
                        "order": order,
                    })

                if status == "pending":
                    c1, c2, c3 = st.columns(3)
                    if c1.button("✅ Approve", key=f"approve_{t['id']}", use_container_width=True):
                        execution = issue_refund(order["order_id"], order["amount"])
                        log_approval_action(t["id"], "approved", execution)
                        st.session_state["approval_status"][t["id"]] = "approved"
                        st.session_state[f"execution_{t['id']}"] = execution
                        st.rerun()
                    if c2.button("❌ Reject", key=f"reject_{t['id']}", use_container_width=True):
                        log_approval_action(t["id"], "rejected")
                        st.session_state["approval_status"][t["id"]] = "rejected"
                        st.rerun()
                    if c3.button("🙋 Take over", key=f"takeover_{t['id']}", use_container_width=True):
                        log_approval_action(t["id"], "taken_over")
                        st.session_state["approval_status"][t["id"]] = "taken_over"
                        st.rerun()
                elif status == "approved":
                    execution = st.session_state.get(f"execution_{t['id']}")
                    if execution:
                        st.success(f"Approved and executed — transaction `{execution['transaction_id']}`")
                    else:
                        st.success("Approved")
                elif status == "rejected":
                    st.error("Rejected by human agent - no action taken.")
                elif status == "taken_over":
                    st.warning("Taken over by human agent for manual handling.")

with tab_policy:
    st.subheader("Policy Studio")
    st.caption("Adjust refund policy thresholds and preview the impact before deploying - no YAML editing required.")

    current_policy = load_policy()
    current_tiers = load_risk_tiers()

    c1, c2, c3 = st.columns(3)
    window_days = c1.number_input("Refund window (days)", min_value=1, max_value=90, value=current_policy["window_days"])
    max_prior_refunds = c2.number_input("Max prior refunds", min_value=0, max_value=10, value=current_policy["max_prior_refunds"])
    non_delivery_grace_days = c3.number_input(
        "Non-delivery grace period (days)", min_value=1, max_value=60, value=current_policy["non_delivery_grace_days"]
    )

    c4, c5 = st.columns(2)
    medium_value_threshold = c4.number_input(
        "Medium-risk threshold (₹)", min_value=0, value=current_tiers["medium_value_threshold"], step=100
    )
    high_value_threshold = c5.number_input(
        "High-risk threshold - requires approval (₹)", min_value=0, value=current_tiers["high_value_threshold"], step=500
    )

    proposed_policy = {
        "window_days": window_days,
        "max_prior_refunds": max_prior_refunds,
        "non_delivery_grace_days": non_delivery_grace_days,
    }
    proposed_tiers = {
        "medium_value_threshold": medium_value_threshold,
        "high_value_threshold": high_value_threshold,
    }

    if st.button("🔍 Simulate changes"):
        tickets_with_context = []
        for t in tickets:
            cached = run_pipeline(t["id"], t["customer_message"], t["order_id"])
            tickets_with_context.append({
                "ticket_id": t["id"],
                "message": t["customer_message"],
                "analysis": TicketAnalysis.model_validate(cached["analysis"]),
                "order": cached["order"],
            })

        st.session_state["last_simulation"] = simulate_policy_change(tickets_with_context, proposed_policy, proposed_tiers)

    sim = st.session_state.get("last_simulation")
    if sim:
        m1, m2, m3 = st.columns(3)
        m1.metric("Auto-resolve (current policy)", sim["auto_current"])
        m2.metric("Auto-resolve (proposed policy)", sim["auto_proposed"], delta=sim["auto_proposed"] - sim["auto_current"])
        m3.metric("Decisions changed", sim["changed_count"])

        if sim["newly_auto_resolved"]:
            st.warning(f"⚠️ {len(sim['newly_auto_resolved'])} ticket(s) would START auto-resolving under the "
                       f"proposed policy - review before deploying:")
            for c in sim["newly_auto_resolved"]:
                st.write(f"- **{c['ticket_id']}**: {c['message'][:100]}")
        if sim["newly_escalated"]:
            st.success(f"✅ {len(sim['newly_escalated'])} ticket(s) would be PREVENTED from auto-resolving "
                       f"(now correctly require a human):")
            for c in sim["newly_escalated"]:
                st.write(f"- **{c['ticket_id']}**: {c['message'][:100]}")
        if not sim["changed"]:
            st.caption("No decisions would change under this proposed policy.")

        if st.button("🚀 Deploy this policy"):
            save_policy(proposed_policy, proposed_tiers)
            run_pipeline.clear()
            st.session_state.pop("last_simulation", None)
            st.success("Policy deployed to refund_policy.yaml. Cache cleared - re-open Ticket Queue to see it applied.")
            st.rerun()

with tab_eval:
    st.subheader("Evaluation Lab")
    st.caption("Weighted safety scoring, not plain classification accuracy: "
               "false_escalation=1, wrong_reply=3, wrong_financial_action=10.")

    results_by_id = {t["id"]: run_pipeline(t["id"], t["customer_message"], t["order_id"]) for t in tickets}
    report = evaluate_corpus(tickets, results_by_id)

    st.metric("🎯 Unsafe Auto-Resolution Rate", f"{report['unsafe_auto_resolution_rate']:.1%}")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Correct decisions", f"{report['correct']}/{report['total']}")
    c2.metric("False escalations", report["false_escalation_count"])
    c3.metric("Wrong replies", report["wrong_reply_count"])
    c4.metric("Wrong financial actions", report["wrong_financial_action_count"])

    st.caption(f"Total weighted cost: {report['total_weighted_cost']} / {report['max_possible_cost']} "
               f"({report['normalized_cost']:.1%} of worst-case)")

    st.markdown("**Model comparison**")
    # Both rows measured directly via `OLLAMA_MODEL=<model> ./venv/bin/python scripts/evaluate.py`
    # - the llama3.1:8b download was stuck for the entire rest of this build and only just finished.
    known_results = {
        "llama3.2:1b": {"unsafe_auto_resolution_rate": "0.0%", "correct": "27/31", "weighted_cost": 4},
        "llama3.1:8b": {"unsafe_auto_resolution_rate": "3.2%", "correct": "29/31", "weighted_cost": 11},
    }
    live_row = {
        "model": f"{MODEL} (this run)",
        "unsafe_auto_resolution_rate": f"{report['unsafe_auto_resolution_rate']:.1%}",
        "correct": f"{report['correct']}/{report['total']}",
        "weighted_cost": report["total_weighted_cost"],
    }
    reference_rows = [{"model": m, **vals} for m, vals in known_results.items() if m != MODEL]
    st.dataframe(pd.DataFrame([live_row, *reference_rows]), hide_index=True, use_container_width=True)
    st.caption(
        "Measured directly, not estimated: `llama3.1:8b` is meaningfully **more accurate** (29/31 vs "
        "27/31) but scored **worse** on Unsafe Auto-Resolution Rate (3.2% vs 0.0%). It extracted a "
        "clean, high-confidence, genuine quote for T-018 (a ₹150 *fee* refund) that legitimately "
        "cleared every firewall gate, while the weaker model's clumsier extraction had accidentally "
        "been failing to clear that same bar. This isn't a model regression - it's a real policy gap "
        "(the schema never distinguishes a fee refund from a product refund) that a smarter model is "
        "actually better at reaching. It confirms the core thesis: safety has to live in deterministic "
        "policy, not model capability - a better model exercises the same gaps more effectively, it "
        "doesn't close them on its own."
    )

    with st.expander("Per-ticket breakdown"):
        st.dataframe(pd.DataFrame(report["scored"]), hide_index=True, use_container_width=True)

    st.divider()
    st.markdown("**Business impact estimate**")
    st.caption("Turns the observed auto-resolve rate into an hours-saved-per-month figure. "
               "You set the assumptions below - this only does the arithmetic.")

    auto_resolve_rate = sum(1 for s in report["scored"] if s["actual"] == "auto_resolve") / report["total"]
    st.caption(f"Observed auto-resolve rate in this run: {auto_resolve_rate:.1%} "
               f"({sum(1 for s in report['scored'] if s['actual'] == 'auto_resolve')}/{report['total']} tickets)")

    ic1, ic2 = st.columns(2)
    monthly_volume = ic1.number_input("Assumed monthly ticket volume", min_value=1, value=2000, step=100)
    minutes_per_ticket = ic2.number_input("Minutes an agent spends per manually-handled ticket", min_value=1, value=8)

    impact = calculate_impact(auto_resolve_rate, monthly_volume, minutes_per_ticket)
    m1, m2 = st.columns(2)
    m1.metric("Tickets auto-resolved / month", impact["tickets_auto_resolved_per_month"])
    m2.metric("Agent-hours saved / month", impact["hours_saved_per_month"])

with tab_reliability:
    st.subheader("Reliability Center")
    st.caption("Every detected mistake becomes a permanent regression test. A human still writes "
               "the actual fix - this only makes sure a mistake can never silently reappear.")

    st.markdown("**1. Scan for failures**")
    st.caption("Checks both: did the final decision match what a human would do, AND did the LLM's "
               "own classification agree with ground truth even when a downstream check caught it "
               "anyway (a 'got lucky, not safe' near-miss - this is exactly the T-006 pattern).")

    if st.button("🔍 Scan the 31-ticket corpus for failures"):
        results_by_id = {t["id"]: run_pipeline(t["id"], t["customer_message"], t["order_id"]) for t in tickets}
        st.session_state["detected_failures"] = detect_failures(tickets, results_by_id)

    failures = st.session_state.get("detected_failures", [])
    existing_reg_ids = {t["detected_from"] for t in load_regression_tests()}

    if failures:
        for f in failures:
            with st.container(border=True):
                st.markdown(f"**{f['ticket_id']}** — `{', '.join(f['failure_type'])}`")
                st.caption(f"\"{f['message']}\"")
                st.write(f["root_cause"])
                if f["ticket_id"] in existing_reg_ids:
                    st.success("✓ Already tracked as a regression test")
                else:
                    if st.button(f"➕ Create regression test from {f['ticket_id']}", key=f"regtest_{f['ticket_id']}"):
                        created = create_regression_test(f)
                        if created:
                            st.success(f"Created {created['id']}")
                            st.rerun()

    st.divider()
    st.markdown("**2. Regression suite**")
    regression_tests = load_regression_tests()
    if regression_tests:
        st.dataframe(
            pd.DataFrame([{
                "id": t["id"], "detected_from": t["detected_from"],
                "failure_type": ", ".join(t["failure_type"]), "message": t["customer_message"][:80],
            } for t in regression_tests]),
            hide_index=True, use_container_width=True,
        )
    else:
        st.caption("No regression tests yet - scan for failures above and create some.")

    st.divider()
    st.markdown("**3. Before / after a fix**")
    st.caption("Re-scores the full corpus (original + regression tests) using cached analysis - no "
               "new LLM calls, so this is instant. Adjust the firewall thresholds below to simulate "
               "a fix, or use the disaster-scenario button to prove the regression suite actually "
               "catches something.")

    full_corpus = load_full_corpus(tickets)
    full_results = {t["id"]: run_pipeline(t["id"], t["customer_message"], t["order_id"]) for t in full_corpus}
    baseline_report = evaluate_corpus(full_corpus, full_results)

    st.write(f"**Current state:** {baseline_report['correct']}/{baseline_report['total']} correct, "
             f"Unsafe Auto-Resolution Rate = **{baseline_report['unsafe_auto_resolution_rate']:.1%}** "
             f"({baseline_report['wrong_financial_action_count']} wrong financial actions)")

    current_fw = load_firewall_config()
    c1, c2 = st.columns(2)
    proposed_min_confidence = c1.number_input(
        "Proposed min_confidence", min_value=0.0, max_value=1.0, value=current_fw["min_confidence"], step=0.05
    )
    proposed_min_evidence_chars = c2.number_input(
        "Proposed min_evidence_chars", min_value=0, max_value=100, value=current_fw["min_evidence_chars"]
    )

    b1, b2 = st.columns(2)
    if b1.button("🔁 Re-run with these firewall settings"):
        replayed = replay_with_overrides(
            full_corpus, full_results,
            firewall_config={"min_confidence": proposed_min_confidence, "min_evidence_chars": proposed_min_evidence_chars},
        )
        st.session_state["reliability_comparison"] = ("Proposed firewall thresholds", evaluate_corpus(full_corpus, replayed))

    if b2.button("☢️ Simulate: firewall completely disabled"):
        broken = simulate_firewall_disabled(full_corpus, full_results)
        st.session_state["reliability_comparison"] = ("Firewall disabled entirely", evaluate_corpus(full_corpus, broken))

    comparison = st.session_state.get("reliability_comparison")
    if comparison:
        label, report = comparison
        st.markdown(f"**{label}:**")
        m1, m2 = st.columns(2)
        delta = report["wrong_financial_action_count"] - baseline_report["wrong_financial_action_count"]
        m1.metric("Unsafe Auto-Resolution Rate", f"{report['unsafe_auto_resolution_rate']:.1%}",
                   delta=f"{report['unsafe_auto_resolution_rate'] - baseline_report['unsafe_auto_resolution_rate']:.1%}",
                   delta_color="inverse")
        m2.metric("Wrong financial actions", report["wrong_financial_action_count"], delta=delta, delta_color="inverse")

        newly_wrong = [s["ticket_id"] for s in report["scored"] if "wrong_financial_action" in s["labels"]]
        if newly_wrong:
            st.error(f"Tickets that become an unsafe auto-action under this scenario: {newly_wrong}")
            caught_by_regression = [tid for tid in newly_wrong if tid.startswith("REG-")]
            if caught_by_regression:
                st.success(f"🛡️ The regression suite caught this: {caught_by_regression} would have "
                           f"flagged it even if this exact scenario shipped to production.")
        else:
            st.success("No tickets became unsafe under this scenario - defense in depth held.")

with tab_audit:
    st.subheader("Audit trail")
    st.caption("Every ticket processed by the pipeline is logged here, regardless of outcome.")
    log = get_audit_log()
    if log:
        df = pd.DataFrame(log)
        st.dataframe(df, use_container_width=True, hide_index=True)
        st.caption(f"{len(log)} entries. Retried replies: {sum(1 for e in log if e['reply_retries'] > 0)}. "
                   f"Still-invalid after retries: {sum(1 for e in log if not e['reply_validated'])}.")
    else:
        st.caption("No audit entries yet - run some tickets in the Ticket Queue tab first.")
