import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.pipeline import process_ticket

TICKETS_PATH = Path(__file__).resolve().parent.parent / "data" / "sample_tickets.json"


def main():
    tickets = json.loads(TICKETS_PATH.read_text())
    auto_count = 0

    for ticket in tickets:
        print(f"\n=== {ticket['id']} (order={ticket['order_id']}) ===")
        print(f"message: {ticket['customer_message']}")

        result = process_ticket(ticket)
        analysis = result["analysis"]
        order = result["order"]
        decision = result["decision"]

        print(f"  analysis: category={analysis.category.value} requested_action={analysis.requested_action.value} "
              f"confidence={analysis.confidence:.2f} evidence={analysis.evidence}")
        print(f"  order:    {order}")
        print(f"  DECISION: {decision['action']} risk={decision.get('risk')} firewall_passed={decision.get('firewall_passed')} ({decision['reason']})")
        if decision["action"] == "auto_resolve":
            auto_count += 1
            print(f"  reply: {decision['reply']}")
        else:
            assist = result["assist"]
            print(f"  assist summary: {assist.summary}")
            print(f"  assist risk:    {assist.escalation_risk.value}")
            print(f"  assist reply:   {assist.draft_reply}")

    print(f"\n{auto_count}/{len(tickets)} tickets auto-resolved, {len(tickets) - auto_count} escalated to a human")


if __name__ == "__main__":
    main()
