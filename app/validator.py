"""Post-generation reply safety check. The agent-assist draft is written by the same class of
model that writes the ticket analysis - it can be just as unreliable, and it writes free text
that nothing else inspects unless we check it here. This is deterministic, same as the firewall:
if a refund wasn't authorized, the reply is not allowed to say otherwise, no matter how
reasonable-sounding the LLM's tone is.

Prompt wording alone can't guarantee this: a live run proved a 1B model still occasionally wrote
order-related language on a login ticket with no order on file, even after the prompt explicitly
said not to (app/assist.py's SYSTEM_PROMPT). So the same deterministic-check-and-retry pattern
already used for refund promises is applied to order-language too - a rule that has to hold no
matter what the model actually wrote, not a suggestion.
"""
import re

from app.assist import draft_agent_assist

PROHIBITED_REFUND_PROMISES = [
    "refund has been approved", "refund is approved", "will process your refund",
    "processing your refund", "refund has been issued", "issued a refund",
    "refund has been processed", "i'll process a refund", "i will process a refund",
    "we'll refund", "we will refund", "provide a refund", "offer a refund",
    "issue a refund", "process a refund", "approve a refund", "approve this refund",
    "refund your", "refund you",
]

# Excludes "in order to" (a common, unrelated English phrase) via the negative lookbehind.
ORDER_LANGUAGE_RE = re.compile(r"(?<!in )\border(s)?\b", re.IGNORECASE)
ORDER_LANGUAGE_VIOLATION = "mentions an order despite no order being on file"

RETRY_HINT = (
    "IMPORTANT: your previous draft incorrectly promised, confirmed, or offered a refund. "
    "This ticket has NOT been authorized for a refund. Do not use any language that approves, "
    "processes, issues, or offers a refund - say the request is under review by the team instead."
)

ORDER_RETRY_HINT = (
    "IMPORTANT: your previous draft mentioned an order, but this ticket has no order on file - "
    "it isn't about an order at all. Rewrite without any order-related language; ask for whatever "
    "information the issue actually needs instead (e.g. account email)."
)

MAX_REPLY_RETRIES = 2


def validate_reply(draft_reply, is_auto_resolve=False, order=None):
    """is_auto_resolve=True means a refund was actually authorized for this ticket - only then
    may the reply say so. order=None means there's no order on file - only then is order-related
    language in the reply flagged as a violation."""
    violations = []
    if not is_auto_resolve:
        lowered = draft_reply.lower()
        violations += [p for p in PROHIBITED_REFUND_PROMISES if p in lowered]
    if order is None and ORDER_LANGUAGE_RE.search(draft_reply):
        violations.append(ORDER_LANGUAGE_VIOLATION)
    return {"valid": len(violations) == 0, "violations": violations}


def draft_validated_reply(message, escalation_reason, order, is_auto_resolve=False,
                           extra_instruction=None, max_retries=MAX_REPLY_RETRIES):
    """Shared by app/pipeline.py and app/gauntlet_loop.py: draft a reply, then check it against
    validate_reply(). If it violates a rule, regenerate with an explicit correction hint - up to
    max_retries times. Same deterministic check for every caller, regardless of which builder
    call is asking or why."""
    assist = None
    validation = None
    instruction = extra_instruction

    for attempt in range(max_retries + 1):
        assist = draft_agent_assist(message, escalation_reason, order=order, extra_instruction=instruction)
        validation = validate_reply(assist.draft_reply, is_auto_resolve=is_auto_resolve, order=order)
        validation["retries"] = attempt
        if validation["valid"]:
            return assist, validation
        hints = []
        if any(v in PROHIBITED_REFUND_PROMISES for v in validation["violations"]):
            hints.append(RETRY_HINT)
        if ORDER_LANGUAGE_VIOLATION in validation["violations"]:
            hints.append(ORDER_RETRY_HINT)
        instruction = " ".join(hints)

    validation["needs_human_review"] = True
    return assist, validation
