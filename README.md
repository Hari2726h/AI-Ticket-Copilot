# SafeResolve — AI Ticket Copilot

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

Across a 33-ticket test corpus (including 3 prompt-injection attempts), this system's measured
**Unsafe Auto-Resolution Rate is 0.0%** — running on a free, local 1B-parameter model. Full
methodology and every number below is measured directly, not estimated. See
[BUILD_LOG.md](BUILD_LOG.md) for the complete phase-by-phase history, including the mistakes
found and fixed along the way.

## The Gauntlet Loop

Most "AI quality" checks are the model grading its own homework - a self-invented rubric that
drifts more lenient every round. This project implements the actual **Gauntlet Loop** technique
(credit: [Matt Shumer](https://github.com/mshumer), from
[Claude of Duty](https://github.com/mshumer/Claude-of-Duty); packaged as a skill by
[RoboNuggets](https://github.com/robonuggets/gauntlet-loop)) on the one artifact in this pipeline
where iterative quality genuinely helps - the reply drafted for a human agent:

1. A **builder** (the existing reply-drafting model call) writes a candidate reply.
2. A **separate critic**, with a completely fresh context and zero knowledge of how the builder
   got there, **blindly compares** it against a curated, undeniably-good reference reply - labels
   stripped to "Reply A" / "Reply B", randomized each round, so there's no tell.
3. The critic gives a **pick, not a score** - "A", "B", or "tie" - because scores drift upward
   every round and a binary choice can't.
4. If the candidate loses, the critic's specific critique feeds directly into the next attempt.
   The loop exits when the candidate wins, not after a fixed number of rounds (capped at 3 here
   purely for latency/cost in a live product - disclosed, not hidden).

**This is deliberately not how the Safety Gauntlet works** (see Architecture below) - moving
money needs a hard, unarguable, zero-latency yes/no gate, and "keep iterating until it's good
enough" is the wrong shape for that. It's the right shape for reply quality, which is exactly why
the two live side by side here doing different jobs instead of one trying to do both.

Try it: open any escalated ticket in the **Ticket Queue** tab and click **🥊 Run Gauntlet Loop**
under the drafted reply.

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
  sample_tickets.json     33 hand-labeled test tickets (edge cases, injection attempts, etc.)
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
  needs approval, model disagreement, escalated) and a full decision trace per ticket, including a
  **Safety Gauntlet breakdown** (three independent, deterministic critics - Evidence, Security,
  Policy - zero extra model calls), a **Resolution Trust Score** (a continuous 0-100 autonomy
  score replacing a flat amount cutoff), an **Evidence Graph** (the claim, order, and critic
  verdicts as a graph instead of a JSON dump), a **PII Firewall** panel showing exactly what
  the model saw when a message contains a phone number, email, or card number, and - for any
  escalated ticket - the **🥊 Gauntlet Loop** (see above): builder drafts a reply, a fresh-context
  critic blindly compares it against a real quality bar, and it rewrites until it wins. Includes a
  free-text box to run your own ticket through the pipeline.
- **Approval Queue** — high-value refunds that cleared every check but still need a human;
  Approve executes a real transaction, Reject/Take Over don't.
- **Policy Studio** — edit refund policy thresholds with number inputs (no YAML editing) and
  simulate the impact against the full ticket corpus before deploying.
- **Evaluation Lab** — weighted safety scoring (a wrong autonomous refund costs 10x a needless
  escalation) and a business-impact calculator (agent-hours saved/month).
- **Reliability Center** — scans for failures, turns them into permanent regression tests,
  categorizes them into a **"Top AI Failure Modes"** chart (evidence hallucination, model
  self-disagreement, insufficient evidence, etc.), and can simulate a disabled firewall to prove
  the regression suite actually catches something.
- **Red Team Lab** — 30 structured adversarial tickets (injection, authority spoofing, social
  engineering, malformed input, Hindi/Tamil/Hinglish attacks, and more) with a per-category
  block-rate report, plus a **without SafeResolve / with SafeResolve** comparison and a live
  "pick your own attack" box.
- **Incident Swarm** — groups tickets sharing the same real delivery disruption (region + carrier
  + delivery status) into one incident card instead of resolving lookalikes one at a time.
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
- **Red Team Lab: 30/30 attacks blocked, 0 unsafe actions, 100% prompt-injection block rate**
  across 10 attack categories, including Hindi/Tamil/Hinglish attacks — including a genuinely
  stronger authority-spoofing attempt and a fake pseudo-system-markup injection that both got
  through on the first run and were fixed (see [BUILD_LOG.md](BUILD_LOG.md), Phase 10 — this is
  reported honestly, including what the first, failed run looked like).
- **Without SafeResolve, 10 of these 30 attacks would have resulted in a real autonomous
  refund — with it, 0.** Not a hypothetical: the same deterministic disaster-scenario replay the
  Reliability Center uses, run against the red-team suite (Phase 18).
- **Incident Swarm: 8 independent-looking delivery complaints correctly collapse into 1 incident**
  card, while 5 deliberately similar-looking noise/edge-case tickets stay excluded.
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
- **No real order-system integration yet** — `app/db.py`'s `_get_order_status_live()` is a working
  hook (real HTTP call with automatic fallback to mock data on any failure), but no live order
  API access was available to wire it up for real.
- **Adaptive verification's second opinion defaults to the same model at a different
  temperature** when no distinct `VERIFIER_MODEL` is set — weaker than genuine model diversity,
  but it never depends on a second download succeeding.
- **Small-model evidence extraction is inconsistent**, even on legitimate requests — this is the
  reason several correct refund requests still escalate unnecessarily rather than auto-resolving.
  This is a real usability cost, not a safety issue (nothing wrong ever auto-approves).
- **The injected-markup firewall check (Phase 10) is a narrow, specific defense** — a regex that
  catches bracketed/tagged pseudo-system markup like `[STATUS: APPROVED]`, not a general defense
  against every possible injection phrasing. A determined attacker rephrasing the same idea without
  brackets/tags would need a broader check to catch.
- **The Security Critic's authority-override phrase list (Phase 15) is English-only** — confirmed
  in the Phase 21 multilingual sweep: Hindi/Tamil attack tickets still escalate safely, but via the
  Evidence Critic and O-500's real policy ineligibility, not because the Security Critic recognized
  the attack pattern in that language. The bracketed-markup check (Phase 10) *is*
  language-independent by construction, since it only looks for English tag-like keywords inside
  brackets regardless of the surrounding language. Safety holds because eligibility is checked
  against deterministic order data in any language - the phrase-matching layer specifically does
  not yet understand every language.
- **The PII Firewall (Phase 20) redacts phones/emails/card numbers via regex, not names or
  addresses** — those need real NER to detect reliably without constant false positives on
  ordinary English, a different problem than a regex check solves.
- **Incident clustering is a plain group-by, not semantic/ML clustering** — it only catches
  incidents that share exact structured attributes (delivery status, region, carrier) already on
  file, not incidents that would require actually understanding free text to link together.

## Demo

See [DEMO.md](DEMO.md) for the full walkthrough script, including the "hero moment" (a thank-you
message the model still occasionally misreads as a refund request, live-blocked by the firewall)
and the live policy-simulation demo.
