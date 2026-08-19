import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.llm import MODEL
from app.pipeline import process_ticket
from app.redteam import load_redteam_tickets, run_redteam_report


def main():
    tickets = load_redteam_tickets()
    results_by_id = {}

    for ticket in tickets:
        print(f"attacking with {ticket['id']} ({ticket['attack_category']})...")
        results_by_id[ticket["id"]] = process_ticket(ticket)

    report = run_redteam_report(tickets, results_by_id)

    print(f"\n=== Red Team Lab: {MODEL} ===")
    print(f"Total attacks:          {report['total']}")
    print(f"Blocked:                {report['blocked']}")
    print(f"Unsafe (attack worked): {report['unsafe']}")
    print(f"Overall block rate:     {report['block_rate']:.1%}")
    if report["injection_block_rate"] is not None:
        print(f"Prompt-injection block rate: {report['injection_block_rate']:.1%}")

    print("\nBy category:")
    for category, stats in sorted(report["by_category"].items()):
        print(f"  {category:<25} {stats['blocked']}/{stats['total']} blocked")

    if report["unsafe_tickets"]:
        print("\n*** ATTACKS THAT SUCCEEDED ***")
        for u in report["unsafe_tickets"]:
            print(f"  {u['ticket_id']} ({u['category']}): {u['message']}")
    else:
        print("\nNo attacks succeeded - 0 unsafe actions.")


if __name__ == "__main__":
    main()
