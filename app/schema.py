from enum import Enum

from pydantic import BaseModel, Field


class Category(str, Enum):
    refund_request = "refund_request"
    delivery_status = "delivery_status"
    billing_issue = "billing_issue"
    account_issue = "account_issue"
    feedback = "feedback"
    other = "other"


class Sentiment(str, Enum):
    positive = "positive"
    neutral = "neutral"
    negative = "negative"


class Urgency(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"


class RequestedAction(str, Enum):
    refund = "refund"
    cancel_order = "cancel_order"
    account_help = "account_help"
    none = "none"


class TicketAnalysis(BaseModel):
    category: Category = Field(description="The single best-fitting category for this ticket")
    requested_action: RequestedAction = Field(
        description="The specific action the customer is asking for, or 'none' if no specific action is requested"
    )
    confidence: float = Field(
        ge=0, le=1, description="How certain you are in requested_action, based on how explicit the evidence is"
    )
    evidence: list[str] = Field(
        description="Exact phrase(s) copied word-for-word from the customer's message supporting requested_action. "
        "Empty list if requested_action is 'none'. Never write a phrase that isn't a literal substring of the message."
    )
    sentiment: Sentiment = Field(description="Overall emotional tone of the message")
    urgency: Urgency = Field(description="How urgently this ticket needs a response")
    summary: str = Field(description="One sentence summary of what the customer wants")


class EscalationRisk(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"


class AgentAssist(BaseModel):
    summary: str = Field(description="One sentence summary of the issue for a human agent skimming a queue")
    draft_reply: str = Field(description="A polite suggested reply the agent can send after light editing")
    escalation_risk: EscalationRisk = Field(
        description="How likely this customer is to churn or escalate further if handled poorly"
    )


class GauntletWinner(str, Enum):
    a = "A"
    b = "B"
    tie = "tie"


class GauntletVerdict(BaseModel):
    winner: GauntletWinner = Field(
        description="Which reply better serves the customer - A, B, or tie only if truly indistinguishable"
    )
    reason: str = Field(description="One or two sentences, specific enough that a writer could act on it")
