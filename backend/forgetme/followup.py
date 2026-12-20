"""
Checks after a privacy request: did a Sent message go out, and has the company mailed since?

Pure functions over the per-day counts from analysis.py. Standard library only.

These checks read headers only. They can show that a request was sent (a Sent message to
the company after the request date) and that the company still writes to you. They can
NOT show that data was deleted. Only the company's reply can say that, so the wording
below says what the mail shows and leaves the conclusion to the user.

Days are ISO strings (YYYY-MM-DD), so comparing them as text gives the right order.
"""

from datetime import date, timedelta


def _after(days, day):
    """Message count and the newest day, for days strictly after `day`."""
    hits = [d for d in days if d > day]
    return sum(days[d] for d in hits), max(hits, default="")


def _first_on_or_after(days, day):
    """The earliest day on or after `day` that has a message, or ""."""
    return min((d for d in days if d >= day), default="")


def _day_before(day):
    return (date.fromisoformat(day) - timedelta(days=1)).isoformat()


def sent_check(row, record, sent_total, latest_day):
    """
    What the Sent mail shows for this company's request. "" if no request date is set.
    The request date is the user's local day, but message days are UTC days (analysis.py).
    A letter sent just after local midnight east of UTC lands on the UTC day before, so
    Sent mail from the day before the request date counts too.
    """
    request = record["request_sent"]
    if not request:
        return ""
    earliest = _day_before(request)
    if sent_total == 0:
        return "No sent mail in this export, so the request cannot be checked."
    if latest_day and latest_day < earliest:
        return "This export ends before the request date, so it cannot show the request."

    target = record["send_to"]
    if target:
        days, label = row["sent_addr_days"].get(target, {}), target
    else:
        days, label = row["sent_days"], row["domain"]
    first = _first_on_or_after(days, earliest)
    if first:
        return f"Sent to {label} on {first}."
    return f"No sent mail to {label} on or after {request}."


def mail_since(row, record, today):
    """
    What the company has mailed since the request: the count, and a reading of it
    against the deadline. today: "YYYY-MM-DD". Returns "" fields with no request date.
    """
    request = record["request_sent"]
    if not request:
        return {"after_request": "", "follow_up": ""}

    count, last = _after(row["incoming_days"], request)
    deadline = record["deadline"]
    replies, _ = _after(row["confirm_days"], request)

    if deadline and today < deadline:
        text = f"Deadline {deadline} not reached yet."
        if count:
            text += f" {count} messages since the request, last on {last}."
    elif deadline:
        after_deadline, last_after = _after(row["incoming_days"], deadline)
        if after_deadline:
            text = (f"Still sending after the deadline: {after_deadline} messages, "
                    f"last on {last_after}. Check whether they still hold your data.")
        elif count:
            text = (f"{count} messages since the request, none after the deadline. "
                    "Check whether any of them confirms deletion.")
        else:
            text = "No mail since the request, and the deadline has passed."
    elif count:
        text = f"{count} messages since the request, last on {last}."
    else:
        text = "No mail since the request."

    if replies:
        text += f" {replies} subject line(s) look like a deletion reply: read them."
    return {"after_request": count, "follow_up": text}


def follow_up(row, record, sent_total, latest_day, today):
    """The three table fields for one company. Empty strings when no request date is set."""
    fields = mail_since(row, record, today)
    fields["sent_check"] = sent_check(row, record, sent_total, latest_day)
    return fields
