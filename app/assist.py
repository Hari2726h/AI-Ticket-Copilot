import os

import ollama

from app.schema import AgentAssist

MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2:1b")

SYSTEM_PROMPT = """You are helping a human support agent respond to a customer ticket that could \
not be auto-resolved. Read the customer's message and the reason it was escalated, then produce:

- summary: one sentence describing what the customer wants, for an agent skimming a queue.
- draft_reply: a short, polite reply the agent could send after light editing. Acknowledge the \
customer's issue specifically. Do NOT promise a refund, discount, or any other concession - the \
agent decides that. If relevant, say the request is being reviewed by the team. If you're asked \
to request specific information from the customer, name the specific thing needed - don't just \
vaguely mention "additional information". Only mention an order, order number, or order ID if \
the customer's issue actually involves one - never use order-related language for an unrelated \
issue like a login, password, or account problem.
- escalation_risk: "high" if the customer sounds angry, mentions repeated contact, threatens to \
leave/chargeback/go to social media; "medium" if frustrated but reasonable; "low" if calm or \
neutral."""


def draft_agent_assist(
    customer_message: str, escalation_reason: str, order: dict = None, extra_instruction: str = None
) -> AgentAssist:
    user_content = (
        f"Customer message: {customer_message}\n\n"
        f"This ticket was escalated to a human because: {escalation_reason}"
    )
    if order is None:
        user_content += (
            "\n\nNo order is on file for this ticket. If resolving this genuinely requires an "
            "order (e.g. a refund or delivery question), explicitly ask for the order number/ID "
            "in the draft reply. If the issue has nothing to do with a specific order (e.g. an "
            "account/login problem), do NOT ask for an order number - ask for whatever "
            "information is actually needed instead (e.g. the account email)."
        )
    if extra_instruction:
        user_content += f"\n\n{extra_instruction}"

    response = ollama.chat(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
        format=AgentAssist.model_json_schema(),
        options={"temperature": 0.2},
    )
    return AgentAssist.model_validate_json(response["message"]["content"])
