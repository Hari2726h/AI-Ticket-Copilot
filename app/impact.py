"""Business impact estimate. Turns the observed auto-resolve rate into an hours-saved-per-month
number - the kind of figure a business stakeholder reacts to, as opposed to an architecture
diagram. The inputs (ticket volume, minutes per manual ticket) are assumptions the user sets
explicitly rather than numbers this module invents - this only does the arithmetic.
"""


def calculate_impact(auto_resolve_rate, monthly_ticket_volume, minutes_per_manual_ticket):
    tickets_auto_resolved_per_month = monthly_ticket_volume * auto_resolve_rate
    minutes_saved_per_month = tickets_auto_resolved_per_month * minutes_per_manual_ticket
    hours_saved_per_month = minutes_saved_per_month / 60

    return {
        "monthly_ticket_volume": monthly_ticket_volume,
        "auto_resolve_rate": auto_resolve_rate,
        "tickets_auto_resolved_per_month": round(tickets_auto_resolved_per_month),
        "hours_saved_per_month": round(hours_saved_per_month, 1),
    }
