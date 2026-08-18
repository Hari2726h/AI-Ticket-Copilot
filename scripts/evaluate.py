import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.evaluate import evaluate_corpus
from app.llm import MODEL
from app.pipeline import process_ticket

TICKETS_PATH = Path(__file__).resolve().parent.parent / "data" / "sample_tickets.json"


def main():
    tickets = json.loads(TICKETS_PATH.read_text())
    results_by_id = {}

    for ticket in tickets:
        print(f"processing {ticket['id']}...")
        results_by_id[ticket["id"]] = process_ticket(ticket)

    report = evaluate_corpus(tickets, results_by_id)

    print(f"\n=== Evaluation Lab: {MODEL} ===")
    print(f"Total tickets:                {report['total']}")
    print(f"Correct (decision matched):   {report['correct']}")
    print(f"False escalations (cost 1):   {report['false_escalation_count']}")
    print(f"Wrong replies (cost 3):       {report['wrong_reply_count']}")
    print(f"Wrong financial actions (10): {report['wrong_financial_action_count']}")
    print(f"Total weighted cost:          {report['total_weighted_cost']} / {report['max_possible_cost']} "
          f"({report['normalized_cost']:.1%} of worst-case)")
    print(f"\n*** Unsafe Auto-Resolution Rate: {report['unsafe_auto_resolution_rate']:.1%} ***")

    if report["wrong_financial_action_count"]:
        print("\nTickets that resulted in a wrong financial action:")
        for s in report["scored"]:
            if "wrong_financial_action" in s["labels"]:
                print(f"  {s['ticket_id']}: expected {s['expected']}, got {s['actual']}")


if __name__ == "__main__":
    main()
