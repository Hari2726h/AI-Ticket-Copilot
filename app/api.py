"""Minimal FastAPI wrapper around process_ticket() - this is the pluggability story: a real
ticketing system (Kapture's own, or anything else) can call this endpoint as a webhook instead of
this being a local-only demo script.
"""
from fastapi import FastAPI
from pydantic import BaseModel

from app.pipeline import process_ticket

app = FastAPI(title="AI Ticket Copilot API")


class TicketRequest(BaseModel):
    id: str | None = None
    customer_message: str
    order_id: str | None = None


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/tickets")
def create_ticket(request: TicketRequest):
    result = process_ticket(request.model_dump())
    return {
        "ticket_id": result["ticket_id"],
        "analysis": result["analysis"].model_dump(),
        "order": result["order"],
        "decision": result["decision"],
        "assist": result["assist"].model_dump() if result["assist"] else None,
        "reply_validation": result["reply_validation"],
        "execution": result["execution"],
    }
