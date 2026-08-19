"""Mock action execution. These simulate the effect of an authorized action - a real
integration would call your real order/refund APIs here instead. Every call returns a
transaction ID so the pipeline can prove something actually happened, not just decided.
"""
from datetime import datetime
from uuid import uuid4


def _transaction_id(prefix):
    return f"{prefix}-{datetime.now().year}-{uuid4().hex[:8].upper()}"


def issue_refund(order_id, amount):
    return {
        "action": "refund",
        "status": "success",
        "transaction_id": _transaction_id("RF"),
        "order_id": order_id,
        "amount": amount,
    }


def cancel_order(order_id):
    return {
        "action": "cancel_order",
        "status": "success",
        "transaction_id": _transaction_id("CN"),
        "order_id": order_id,
    }


def reschedule_delivery(order_id):
    return {
        "action": "reschedule_delivery",
        "status": "success",
        "transaction_id": _transaction_id("RS"),
        "order_id": order_id,
    }


def send_tracking_link(order_id):
    return {
        "action": "send_tracking_link",
        "status": "success",
        "transaction_id": _transaction_id("TR"),
        "order_id": order_id,
    }
