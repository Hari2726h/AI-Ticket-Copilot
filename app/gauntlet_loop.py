"""The Gauntlet Loop (the actual technique - builder + a separate, harsh, fresh-context critic +
a blind comparison against a real quality bar, looping until the work wins). Credit: the
technique is Matt Shumer's, from Claude of Duty; this module applies it to one real place in this
app where iterative quality actually matters - the drafted reply an agent sends to an escalated
customer.

This is deliberately a different animal from the Safety Gauntlet (app/firewall.py): the Safety
Gauntlet is deterministic and makes zero model calls, because money moving needs a hard,
unarguable gate. A drafted reply's *quality* - is it specific, empathetic, does it set a real
expectation - genuinely benefits from iteration the way a yes/no safety check doesn't. So this
one spends real model calls on purpose, only for the one artifact where that trade is worth it,
and never for anything that touches money.

Three disclosed deviations from the pure technique, all for running as a live product rather than
a one-off interactive skill:
  1. The quality bar is a curated, hand-written reference reply per escalation-risk tier, not a
     live-fetched external artifact - there's no internet access in this environment. It is still
     a concrete, inspectable, comparable thing, not an invented rubric the critic grades against.
  2. The loop is capped at MAX_ROUNDS instead of running forever - a fixed round count is called
     out by the technique's own authors as a failure mode, but an uncapped loop in a live product
     is a real cost/latency risk. Capped-and-disclosed beats silently uncapped.
  3. The critic itself is a small (1B-parameter) local model, and a live run caught it giving a
     verdict that didn't track its own stated reasoning - it picked the less-specific reply while
     citing "specificity" as the reason. This is the exact same small-model-judgment problem
     app/verifier.py already discloses for ticket classification, now showing up in the judge
     role too. Same fix, same pattern: JUDGE_MODEL lets the critic run on a genuinely distinct
     (ideally stronger) model than the builder, falling back to the same model if unset - this
     upgrades automatically the moment a second model is available, no other code changes needed.
"""
import os
import random

import ollama

from app.schema import GauntletVerdict
from app.validator import draft_validated_reply

MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2:1b")
JUDGE_MODEL = os.environ.get("JUDGE_MODEL")
MAX_ROUNDS = 3

# Curated, hand-written "undeniably good" reference replies - the bar the builder has to beat or
# match. Each is deliberately specific and empathetic without being saccharine, and - just as
# importantly - makes zero claims about internal process ("escalated to a team lead", "flagged
# for priority review") or a specific SLA ("within 2 hours") that this system has no way to
# actually back. An earlier version of these bars did make those claims, which is a real
# no-unauthorized-promise violation of this project's own rule (app/validator.py) applied to the
# bar itself, not just the builder's draft - caught in review, fixed here. "Undeniably good" and
# "honest about what we can actually deliver" both have to be true at once.
QUALITY_BARS = {
    "low": (
        "Thanks for reaching out, and sorry for the trouble with your order. Could you confirm "
        "your order number so I can check the exact status? I'll get back to you with a real "
        "answer within one business day."
    ),
    "medium": (
        "I completely understand the frustration - waiting on something that hasn't shown up yet "
        "is genuinely annoying, and I'm sorry it's taken this long. I'm looking into this myself "
        "right now, and I'll follow up with you directly as soon as I have a real answer, not "
        "just a status update. Thank you for your patience while I sort this out."
    ),
    "high": (
        "I hear you, and you're right to be upset - this should have been sorted out already, and "
        "I'm sorry it wasn't. I'm looking into this myself right now so it doesn't bounce around "
        "again, and I'll come back to you directly with a real resolution, not just an update. "
        "You won't need to re-explain this to anyone else."
    ),
}

JUDGE_SYSTEM_PROMPT = """You are a harsh, skeptical quality judge for customer support replies. \
You will be shown two candidate replies to the same customer situation, labeled "Reply A" and \
"Reply B". You have no information about where either reply came from - judge only what's on \
the page, never assume one is a draft and one is a reference.

Pick the reply a real customer would find more genuinely helpful: specific to their actual \
problem, empathetic without being saccharine, sets a concrete next step or timeline, and never \
promises a refund/discount/concession outright (only a human agent may promise that).

Default to skepticism. Call it a "tie" only if the two replies are truly indistinguishable in \
quality - not because you're being diplomatic. Never give a score out of 10 - pick A, B, or tie, \
and say why in one or two sentences, specific enough that a writer could act on it. Your reason \
must only describe what is actually written in the reply you're crediting - never attribute a \
phrase, promise, or detail to a reply that doesn't contain it, even if it appears in the other one."""


def judge_reply_pair(customer_message, escalation_reason, reply_a, reply_b):
    """The critic. A completely fresh model call with no memory of how either reply was written -
    it never sees the builder's reasoning, retries, or effort. Runs on JUDGE_MODEL if set (a
    genuinely distinct, ideally stronger model than the builder), else falls back to the same
    model - see the module docstring's disclosed deviation #3. Returns a GauntletVerdict."""
    user_content = (
        f"Customer message: {customer_message}\n\n"
        f"Why this ticket was escalated: {escalation_reason}\n\n"
        f"Reply A:\n{reply_a}\n\n"
        f"Reply B:\n{reply_b}"
    )
    response = ollama.chat(
        model=JUDGE_MODEL or MODEL,
        messages=[
            {"role": "system", "content": JUDGE_SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
        format=GauntletVerdict.model_json_schema(),
        options={"temperature": 0.3},
    )
    return GauntletVerdict.model_validate_json(response["message"]["content"])


def run_gauntlet_loop(customer_message, escalation_reason, order=None, max_rounds=MAX_ROUNDS):
    """Builder (draft_agent_assist) drafts a reply. The bar reply for that risk tier is pulled
    from QUALITY_BARS. The two are shown to the judge in a randomized A/B slot each round - blind,
    so there's no positional or "which one looks like a draft" tell. If the candidate doesn't win
    (or tie), its specific critique is fed back into the next builder attempt, and the loop tries
    again - up to max_rounds.

    Every round's candidate is checked by app/validator.py before it ever reaches the judge - the
    same deterministic no-unauthorized-promise, no-order-language-with-no-order rule used in the
    main pipeline. A live run proved prompt wording alone doesn't reliably stop a 1B model from
    slipping order-language into a no-order reply, so this can't be left to the prompt alone.

    Returns {"won": bool, "rounds": int, "final_reply": AgentAssist, "history": [...]}.
    """
    history = []
    critique = None
    candidate = None

    for round_num in range(1, max_rounds + 1):
        candidate, safety_check = draft_validated_reply(
            customer_message, escalation_reason, order, extra_instruction=critique
        )
        bar_reply = QUALITY_BARS[candidate.escalation_risk.value]

        candidate_is_a = random.random() < 0.5
        reply_a = candidate.draft_reply if candidate_is_a else bar_reply
        reply_b = bar_reply if candidate_is_a else candidate.draft_reply

        verdict = judge_reply_pair(customer_message, escalation_reason, reply_a, reply_b)

        if verdict.winner == "tie":
            candidate_won = True
        elif verdict.winner == "A":
            candidate_won = candidate_is_a
        else:
            candidate_won = not candidate_is_a

        history.append({
            "round": round_num,
            "candidate_reply": candidate.draft_reply,
            "bar_reply": bar_reply,
            "escalation_risk": candidate.escalation_risk.value,
            "candidate_slot": "A" if candidate_is_a else "B",
            "verdict_winner": verdict.winner.value,
            "verdict_reason": verdict.reason,
            "candidate_won": candidate_won,
            "safety_retries": safety_check["retries"],
            "safety_needs_human_review": safety_check.get("needs_human_review", False),
        })

        if candidate_won:
            return {"won": True, "rounds": round_num, "final_reply": candidate, "history": history}

        critique = (
            f'A strict quality reviewer preferred a different reply for this reason: "{verdict.reason}" '
            f"Rewrite your reply to specifically fix that critique - don't just rephrase, address the actual issue."
        )

    return {"won": False, "rounds": max_rounds, "final_reply": candidate, "history": history}
