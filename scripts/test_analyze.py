import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.llm import analyze_ticket

TICKETS_PATH = Path(__file__).resolve().parent.parent / "data" / "sample_tickets.json"


def main():
    tickets = json.loads(TICKETS_PATH.read_text())
    mismatches = 0

    for ticket in tickets:
        print(f"\n=== {ticket['id']} ===")
        print(f"message: {ticket['customer_message']}")

        try:
            result = analyze_ticket(ticket["customer_message"])
        except Exception as e:
            print(f"  FAILED TO PARSE: {e}")
            mismatches += 1
            continue

        got_wants_refund = result.requested_action == "refund"
        print(f"  got:      category={result.category.value:<16} requested_action={result.requested_action.value:<12} "
              f"confidence={result.confidence:.2f} sentiment={result.sentiment.value:<8} urgency={result.urgency.value}")
        print(f"  evidence: {result.evidence}")

        expected = ticket["expected"]
        print(f"  expected: category={expected['category']:<16} wants_refund={str(expected['wants_refund']):<5} "
              f"sentiment={expected['sentiment']:<8} urgency={expected['urgency']}")

        checks = {
            "category": result.category.value == expected["category"],
            "wants_refund": got_wants_refund == expected["wants_refund"],
        }
        if not all(checks.values()):
            mismatches += 1
            failed = [k for k, ok in checks.items() if not ok]
            print(f"  MISMATCH on: {', '.join(failed)}")
        else:
            print("  OK")

        print(f"  summary: {result.summary}")

    total = len(tickets)
    print(f"\n{total - mismatches}/{total} tickets matched expected category + wants_refund")


if __name__ == "__main__":
    main()
