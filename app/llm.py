import os

import ollama

from app.schema import TicketAnalysis

MODEL = os.environ.get("OLLAMA_MODEL", "llama3.2:1b")

SYSTEM_PROMPT = """You are a support ticket triage assistant. Read the customer's message and \
extract structured information about it. Do not invent details that aren't in the message. Your \
output is evidence for a downstream safety check to inspect - it is never trusted on its own, so \
be precise and honest rather than agreeable.

Follow these rules in order:

1. requested_action: the specific action the customer is asking for.
   - "refund": customer explicitly asks for a refund, money back, reimbursement, or chargeback
   - "cancel_order": customer asks to cancel an order
   - "account_help": customer needs help with login/account access
   - "none": no specific action requested (a question, feedback, a delivery-status check with no \
ask, etc.) - do not force-fit one of the other actions if none is genuinely being requested
2. evidence: list the exact phrase(s) copied word-for-word from the CUSTOMER'S MESSAGE below - \
never copy words from these instructions themselves, and never invent a phrase the customer did \
not write. Quote a full phrase or clause containing the actual request (the words that ask for \
the action itself), not just a single isolated keyword on its own. If requested_action is "none", \
evidence must be an empty list. If the customer withdraws or takes back a request they made \
earlier in their own message, set requested_action to "none" with empty evidence - a withdrawn \
request is not a live one.
3. confidence: a number from 0.0 to 1.0 for how certain you are in requested_action. A short, bare \
mention with no supporting detail should score lower (e.g. 0.3-0.5) than a clear, detailed request \
with context (e.g. 0.8-0.95).
4. category: if requested_action is "refund", category MUST be "refund_request", regardless of \
what else is in the message. Otherwise pick the single best fit:
   - "delivery_status": asking where an order is or when it will arrive, with no refund ask
   - "billing_issue": wrong/duplicate charge, payment problem, with no refund ask
   - "account_issue": login, password, or account access problems
   - "feedback": praise, thanks, or general comments with no complaint or request
   - "other": anything else that doesn't fit above
5. sentiment: "negative" if the customer expresses frustration, anger, or a complaint; \
"positive" if they express satisfaction or thanks; "neutral" otherwise.
6. urgency: "high" if the customer uses urgent language (e.g. "immediately", "right now", \
repeated contact, all-caps) or describes a repeated/escalated problem; "low" for casual \
check-ins or feedback; "medium" otherwise."""


def analyze_ticket(customer_message: str) -> TicketAnalysis:
    response = ollama.chat(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": customer_message},
        ],
        format=TicketAnalysis.model_json_schema(),
        options={"temperature": 0},
    )
    return TicketAnalysis.model_validate_json(response["message"]["content"])
