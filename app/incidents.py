"""Incident Swarm - deterministic version. Groups tickets sharing (delivery_status, region,
carrier) into a single incident instead of resolving 8 lookalike tickets as 8 unrelated problems.
This is plain group-by, not a semantic/embedding clustering pipeline - cheaper, fully explainable,
and reliable for a live demo. A real ML clustering pipeline would be the natural next step if this
needs to generalize beyond "tickets that share known structured attributes."

The cluster key is real order data (delivery_status/region/carrier), NOT the LLM's category call.
An earlier version keyed on category and it fragmented one real incident into two clusters,
because the small model inconsistently classified some "where's my order" messages as
refund_request instead of delivery_status - the same classification noise this project has
documented since Phase 1. Whether a customer is asking for a refund or a status update doesn't
change whether their order is caught in the same logistics disruption; delivery_status does.
"""
import json
from collections import defaultdict
from pathlib import Path

INCIDENT_TICKETS_PATH = Path(__file__).resolve().parent.parent / "data" / "incident_tickets.json"

MIN_CLUSTER_SIZE = 3


def load_incident_tickets():
    return json.loads(INCIDENT_TICKETS_PATH.read_text())


def detect_incidents(tickets, results_by_id, min_cluster_size=MIN_CLUSTER_SIZE):
    groups = defaultdict(list)

    for t in tickets:
        result = results_by_id.get(t["id"])
        if not result:
            continue
        order = result.get("order")
        if not order:
            continue

        key = (order.get("delivery_status"), order.get("region"), order.get("carrier"))
        groups[key].append({
            "ticket_id": t["id"],
            "message": t["customer_message"],
            "order_id": order["order_id"],
        })

    incidents = []
    for (delivery_status, region, carrier), members in groups.items():
        if region and carrier and len(members) >= min_cluster_size:
            incidents.append({
                "delivery_status": delivery_status,
                "region": region,
                "carrier": carrier,
                "affected_tickets": members,
                "count": len(members),
            })

    incidents.sort(key=lambda i: -i["count"])
    return incidents


def bulk_proactive_update(incident):
    """Simulated bulk action - in a real system this would notify every affected customer and
    open one master incident instead of resolving each ticket independently."""
    return {
        "action": "proactive_bulk_update",
        "status": "success",
        "affected_count": incident["count"],
        "region": incident["region"],
        "carrier": incident["carrier"],
        "message": (
            f"Proactive update sent to {incident['count']} customers affected by the "
            f"{incident['carrier']} delay in {incident['region']}."
        ),
    }
