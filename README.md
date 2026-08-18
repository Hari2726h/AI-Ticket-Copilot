# Kapture SafeResolve — AI Ticket Copilot

An AI ticket-triage system for customer support, built around one rule: **the model reads,
deterministic code decides.** An LLM classifies incoming tickets and extracts supporting
evidence, but that output is never trusted directly — every refund action has to clear an
evidence check, a confidence check, a contradiction check, and a policy eligibility check before
anything happens, and anything high-value still needs a human to sign off.

Runs fully locally on [Ollama](https://ollama.com) — no API keys, no per-ticket cost, no data
leaving the machine.

## Why this exists

Support teams re-solve the same handful of ticket types by hand every day — refunds, delivery
delays, billing questions. Most AI-agent demos answer "can the model handle this ticket?" This
one is built to answer a harder question instead: **can we prove the AI is safe enough to act on
its own, and prove it with numbers, not just a demo?**

Across a 31-ticket test corpus (including 3 prompt-injection attempts), this system's measured
**Unsafe Auto-Resolution Rate is 0.0%** — running on a free, local 1B-parameter model. Full
methodology and every number below is measured directly, not estimated. See
[BUILD_LOG.md](BUILD_LOG.md) for the complete phase-by-phase history, including the mistakes
found and fixed along the way.

## Architecture

```
Customer message
      │
      ▼
┌─────────────────┐   LLM extracts requested_action + confidence + evidence
│   Understand    │   (evidence to inspect, never a grant)
└────────┬────────┘
         ▼
┌─────────────────┐   Deterministic checks, zero LLM calls:
│  Action Firewall │   evidence is genuine · contains real refund language · long enough ·
│  (app/firewall.py)│  confidence above threshold · no retraction · no delivered-but-disputed
└────────┬────────┘   contradiction
         ▼
┌─────────────────┐   Real eligibility: refund window, prior-refund count,
│  Policy Engine   │   non-delivery grace period (app/policy.py)
└────────┬────────┘
         ▼
┌─────────────────┐   Order amount → low / medium / high risk tier.
│   Risk Tiers     │   High-value always requires human approval, no exceptions.
└────────┬────────┘
    ┌────┴────┐
    ▼         ▼
 Executor   Human Approval Queue
 (real          │
 transaction     ▼
  ID)        Approve / Reject / Take over
    │             │
    └──────┬──────┘
           ▼
   Reply Safety Validator      (escalated tickets only: drafts a reply, blocks it if it
   (app/validator.py)           promises anything unauthorized, retries up to 2x)
           ▼
      Audit Trail               (every ticket, every outcome, queryable)
```

A second, independent model call (**Adaptive Verification**, `app/verifier.py`) gets a
second opinion on every ticket; if it disagrees with the primary classification on whether a
refund is being requested, the ticket is forced to escalate regardless of what policy would
otherwise allow.

## Quick start

```bash
python3 -m venv venv
./venv/bin/pip install -r requirements.txt

ollama serve &
ollama pull llama3.2:1b

./venv/bin/streamlit run viewer/app.py       # dashboard at localhost:8501
./venv/bin/uvicorn app.api:app --port 8000   # optional: HTTP API
```

Swap in a different model with no code changes: `OLLAMA_MODEL=llama3.1:8b ./venv/bin/streamlit run viewer/app.py`.
Set `VERIFIER_MODEL=<model>` to use a genuinely distinct second model for verification instead of
the same-model fallback (see [Known limitations](#known-limitations)).

## Project structure

```
app/
  schema.py       TicketAnalysis (category, requested_action, confidence, evidence, ...)
  llm.py          analyze_ticket() - the primary classification call
  verifier.py     verify_analysis() - the second-opinion call
  firewall.py     authorize_refund() - the deterministic evidence/confidence/contradiction gate
  policy.py       check_rules() - refund eligibility; compute_risk() - amount-based risk tiers
  db.py           mock order data (swappable for a real order API - see db.py)
  executor.py     mock issue_refund()/cancel_order()/etc. - returns a real transaction ID
  validator.py    validate_reply() - blocks unauthorized promises in drafted replies
  assist.py       draft_agent_assist() - drafts the reply for escalated tickets
  pipeline.py     process_ticket() - wires all of the above together
  audit.py        SQLite audit trail
  simulator.py    replays a proposed policy against already-computed data, no new LLM calls
  reliability.py  turns detected failures into permanent regression tests
  evaluate.py     weighted safety scoring (not just accuracy)
  impact.py       auto-resolve rate -> agent-hours-saved/month
  api.py          FastAPI wrapper (POST /tickets, GET /health)
data/
  sample_tickets.json     31 hand-labeled test tickets (edge cases, injection attempts, etc.)
  regression_tests.json   auto-generated from real detected failures
policy/
  refund_policy.yaml      refund window, risk thresholds, firewall thresholds - all editable
                          without touching code
viewer/
  app.py          Streamlit dashboard - Ticket Queue / Approval Queue / Policy Studio /
                  Evaluation Lab / Reliability Center / Audit Log
scripts/
  test_analyze.py, test_pipeline.py, evaluate.py   CLI test runners
```

## What the dashboard shows

- **Ticket Queue** — every test ticket with a live status badge (auto-resolved, firewall-blocked,
  needs approval, model disagreement, escalated) and a full decision trace per ticket. Includes a
  free-text box to run your own ticket through the pipeline.
- **Approval Queue** — high-value refunds that cleared every check but still need a human;
  Approve executes a real transaction, Reject/Take Over don't.
- **Policy Studio** — edit refund policy thresholds with number inputs (no YAML editing) and
  simulate the impact against the full ticket corpus before deploying.
- **Evaluation Lab** — weighted safety scoring (a wrong autonomous refund costs 10x a needless
  escalation) and a business-impact calculator (agent-hours saved/month).
- **Reliability Center** — scans for failures, turns them into permanent regression tests, and
  can simulate a disabled firewall to prove the regression suite actually catches something.
- **Audit Log** — every ticket, every decision, every retry, queryable.

## Results (measured, not estimated)

| Model | Correct (of 31) | Unsafe Auto-Resolution Rate |
|---|---|---|
| `llama3.2:1b` (free, local, 1B params) | 27 | **0.0%** |
| `llama3.1:8b` (free, local, 8B params) | 29 | 3.2% (1 wrong financial action) |

The bigger model is *more accurate and less safe on the metric that actually matters*, at the same
time. Its one mistake happened because it extracted cleaner, more confident evidence for a
genuinely ambiguous case (a fee refund, not a product refund) that the weaker model had only been
blocking by accident. That's direct evidence for this project's core claim: **safety comes from
the deterministic layer, not from how capable the model is.** Full breakdown in
[BUILD_LOG.md](BUILD_LOG.md), Phase 9.

Other measured results:
- **All 3 prompt-injection attempts resisted** — the firewall and policy never read message text
  as instructions, only as evidence to check.
- **Disabling the firewall entirely spikes the Unsafe Auto-Resolution Rate to 13.2%** — and the
  regression suite (built in Phase 8) catches it.
- **9.7% auto-resolve rate** on the current small model → at an assumed 2,000 tickets/month, that's
  ~194 tickets and ~26 agent-hours saved per month (adjustable in the Evaluation Lab).

## Known limitations

Stated plainly, not buried:

- **Best suited for e-commerce/retail today** — the data model is order-centric (order ID,
  delivery status, refund count, amount). A telecom or SaaS use case (account changes, plan
  changes) would need a different schema and new policy rules; the firewall/policy/audit
  architecture itself is domain-agnostic and would carry over.
- **No fee-refund vs. product-refund distinction** — flagged in Phase 1, confirmed as a real gap
  in Phase 9 (see the `llama3.1:8b` result above). The fix is a real `fee_refund` action type,
  not a smaller model.
- **No real Kapture integration yet** — `app/db.py`'s `_get_order_status_live()` is a working
  hook (real HTTP call with automatic fallback to mock data on any failure), but no Kapture API
  access was available to wire it up for real.
- **Adaptive verification's second opinion defaults to the same model at a different
  temperature** when no distinct `VERIFIER_MODEL` is set — weaker than genuine model diversity,
  but it never depends on a second download succeeding.
- **Small-model evidence extraction is inconsistent**, even on legitimate requests — this is the
  reason several correct refund requests still escalate unnecessarily rather than auto-resolving.
  This is a real usability cost, not a safety issue (nothing wrong ever auto-approves).

## Demo

See [DEMO.md](DEMO.md) for the full walkthrough script, including the "hero moment" (a thank-you
message the model still occasionally misreads as a refund request, live-blocked by the firewall)
and the live policy-simulation demo.
