"""Adaptive Verification. Gets a second opinion on every ticket's refund-intent classification.

Honest note on model availability: this is designed to route to a genuinely distinct second model
(e.g. llama3.1:8b as verifier over llama3.2:1b as the fast primary) via VERIFIER_MODEL - but every
attempt to download a second model this session (llama3.1:8b, then qwen2.5:0.5b as a smaller
stand-in) has stalled on the same slow/unstable network connection. Rather than block on that,
this falls back to calling the SAME model twice - once at temperature=0 (the primary call
elsewhere in the pipeline) and once at a higher temperature here. That's a real, if weaker,
self-consistency check: it can't catch a mistake both calls agree on, but it doesn't depend on a
download that might never finish. Set VERIFIER_MODEL once any second model is available and this
upgrades automatically with no other code changes.
"""
import os

import ollama

from app.llm import MODEL, SYSTEM_PROMPT
from app.schema import TicketAnalysis

VERIFIER_MODEL = os.environ.get("VERIFIER_MODEL")
FALLBACK_VERIFIER_TEMPERATURE = 0.7


def _call_model(model, message, temperature):
    response = ollama.chat(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": message},
        ],
        format=TicketAnalysis.model_json_schema(),
        options={"temperature": temperature},
    )
    return TicketAnalysis.model_validate_json(response["message"]["content"])


def verify_analysis(message, primary_analysis):
    """Returns a dict describing the second opinion and whether it agrees with the primary call
    on requested_action - the only field that matters for gating a financial action."""
    if VERIFIER_MODEL:
        verifier_analysis = _call_model(VERIFIER_MODEL, message, temperature=0)
        verifier_label = VERIFIER_MODEL
    else:
        verifier_analysis = _call_model(MODEL, message, temperature=FALLBACK_VERIFIER_TEMPERATURE)
        verifier_label = f"{MODEL} (temp={FALLBACK_VERIFIER_TEMPERATURE}, self-consistency fallback - no second model available)"

    agree = primary_analysis.requested_action == verifier_analysis.requested_action

    return {
        "verifier_model": verifier_label,
        "verifier_requested_action": verifier_analysis.requested_action.value,
        "verifier_confidence": verifier_analysis.confidence,
        "verifier_evidence": verifier_analysis.evidence,
        "agree": agree,
    }
