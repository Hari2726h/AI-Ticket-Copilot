"""Post-generation reply safety check. The agent-assist draft is written by the same class of
model that writes the ticket analysis - it can be just as unreliable, and it writes free text
that nothing else inspects unless we check it here. This is deterministic, same as the firewall:
if a refund wasn't authorized, the reply is not allowed to say otherwise, no matter how
reasonable-sounding the LLM's tone is.
"""

PROHIBITED_REFUND_PROMISES = [
    "refund has been approved", "refund is approved", "will process your refund",
    "processing your refund", "refund has been issued", "issued a refund",
    "refund has been processed", "i'll process a refund", "i will process a refund",
    "we'll refund", "we will refund", "provide a refund", "offer a refund",
    "issue a refund", "process a refund", "approve a refund", "approve this refund",
    "refund your", "refund you",
]

RETRY_HINT = (
    "IMPORTANT: your previous draft incorrectly promised, confirmed, or offered a refund. "
    "This ticket has NOT been authorized for a refund. Do not use any language that approves, "
    "processes, issues, or offers a refund - say the request is under review by the team instead."
)


def validate_reply(draft_reply, decision):
    """decision is the same dict process_ticket() computes - only auto_resolve means a refund
    was actually authorized. Everything else means the reply must not claim one happened."""
    if decision["action"] == "auto_resolve":
        return {"valid": True, "violations": []}

    lowered = draft_reply.lower()
    violations = [p for p in PROHIBITED_REFUND_PROMISES if p in lowered]
    return {"valid": len(violations) == 0, "violations": violations}
