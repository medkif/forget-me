"""Combine analysis rows with triage decisions and the summary tiles. Pure functions."""

import calendar
from datetime import date

from .followup import follow_up

DORMANT_YEARS = 2

# Columns the app shows and exports, in order. Subjects are added only when opted in.
APP_FIELDS = [
    "domain", "sender_name", "emails", "first_seen", "last_seen",
    "likely_account", "account_signal_emails", "dormant", "gmail_category",
    "sent_to_address", "sender_addresses", "via_esp",
    "status", "notes", "request_sent", "deadline", "send_to",
    "sent_check", "after_request", "follow_up",
]


def years_ago(day, years):
    """The same calendar day `years` earlier; 29 Feb falls back to 28 Feb."""
    year = day.year - years
    last_day = calendar.monthrange(year, day.month)[1]
    return date(year, day.month, min(day.day, last_day))


def is_dormant(last_seen, cutoff):
    """True if the last email is before the cutoff. Unknown dates are not dormant."""
    if not last_seen:
        return False
    return date.fromisoformat(last_seen) < cutoff


def build_view(rows, total_messages, triage_for, today, sent_total=0, latest_day=""):
    """
    rows: from analysis.company_rows().
    triage_for: function(key) -> triage record dict.
    sent_total, latest_day: from the analysis (Sent messages seen, newest message date).
    Returns {"summary": {...}, "companies": [...]} with APP_FIELDS per company.
    """
    cutoff = years_ago(today, DORMANT_YEARS)
    companies = []
    for row in rows:
        triage = triage_for(row["key"])
        merged = dict(row)
        merged["status"] = triage["status"]
        merged["notes"] = triage["notes"]
        merged["request_sent"] = triage["request_sent"]
        merged["deadline"] = triage["deadline"]
        merged["send_to"] = triage["send_to"]
        merged["dormant"] = "yes" if is_dormant(row["last_seen"], cutoff) else ""
        merged.update(follow_up(row, triage, sent_total, latest_day, today.isoformat()))
        companies.append(merged)

    summary = {
        "messages": total_messages,
        "sent_messages": sent_total,
        "companies": len(companies),
        "likely_accounts": sum(1 for c in companies if c["likely_account"] == "yes"),
        "dormant": sum(1 for c in companies if c["dormant"] == "yes"),
        "dormant_before": cutoff.isoformat(),
    }
    return {"summary": summary, "companies": companies}
