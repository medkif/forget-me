"""
Draft request emails for the Drafts tab: the letter, the recipient check and a Gmail
compose link. The user opens the link in their own browser and presses Send there.
Standard library only. Makes no connections.
"""

import re
from urllib.parse import quote, urlencode

from .letters import NAME_PLACEHOLDER, letter_body, letter_subject

DRAFT_STATUS = "Delete"           # only these companies get a draft
LETTER_TYPE = "erasure"
# Gmail compose links carry the whole letter in the URL. A very long one may be cut off,
# so such a draft shows only the copy button.
MAX_LINK_LENGTH = 8000
MAX_EMAIL_LENGTH = 254
MAX_NAME_LENGTH = 100
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")
CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


def valid_email(value):
    return len(value) <= MAX_EMAIL_LENGTH and bool(EMAIL_RE.match(value))


def domain_of(address):
    return address.rsplit("@", 1)[-1].lower()


def related(a, b):
    """True if one domain is the other, or a subdomain of it."""
    a, b = a.lower().strip("."), b.lower().strip(".")
    return a == b or a.endswith("." + b) or b.endswith("." + a)


def check_name(name):
    """The signature name: trimmed, one line, at most MAX_NAME_LENGTH characters. Empty is allowed."""
    name = (name or "").strip()
    if len(name) > MAX_NAME_LENGTH or CONTROL_CHARS.search(name):
        raise ValueError(f"name must be at most {MAX_NAME_LENGTH} characters on one line")
    return name


def compose_url(to, subject, body):
    query = urlencode({"view": "cm", "fs": "1", "to": to, "su": subject, "body": body},
                      quote_via=quote)
    return "https://mail.google.com/mail/?" + query


def build_draft(company, send_to, today, name="", your_address=""):
    """
    company: a row from the app's company view (key, domain, sender_name).
    send_to: the recipient the user typed, or "".
    today: "YYYY-MM-DD". name: the signature name, or "" to keep the placeholder.
    your_address: the user's own address, as the user typed it into the app. Never taken
    from the mail export. "" leaves the placeholder in the letter.
    """
    domain = company["domain"]
    sender = company.get("sender_name", "")
    subject = letter_subject(LETTER_TYPE)
    body = letter_body(LETTER_TYPE, {"sender_name": sender, "domain": domain,
                                     "sent_to_address": your_address}, today)
    if name:
        body = body.replace(NAME_PLACEHOLDER, name)

    # The request is marked sent by the user; the app cannot see Gmail. sent_check is what a
    # later export's Sent mail shows for it (followup.py), "" until a request date is set.
    draft = {"key": company["key"], "domain": domain, "company": sender, "to": send_to,
             "subject": subject, "body": body, "gmail_url": "", "warnings": [],
             "request_sent": company.get("request_sent", ""),
             "deadline": company.get("deadline", ""),
             "sent_check": company.get("sent_check", "")}
    if not send_to:
        draft["warnings"].append("Add the company's privacy address to get a link.")
        return draft
    if not valid_email(send_to):
        draft["warnings"].append("This is not a valid email address.")
        return draft
    if your_address and send_to.lower() == your_address.lower():
        # Opening this would address the letter to you, not to the company. No link.
        draft["warnings"].append("This is your own address. Type the company's privacy address here.")
        return draft
    if not related(domain_of(send_to), domain):
        draft["warnings"].append(f"The address is at {domain_of(send_to)}, not at {domain}. "
                                 "Check it before sending.")
    url = compose_url(send_to, subject, body)
    if len(url) <= MAX_LINK_LENGTH:
        draft["gmail_url"] = url
    else:
        draft["warnings"].append("The letter is too long for a link. Use Copy letter instead.")
    return draft


def build_drafts(companies, send_to_for, today, name="", your_address=""):
    """Drafts for every company decided Delete. send_to_for(key) gives the saved recipient."""
    return [build_draft(c, send_to_for(c["key"]), today, name, your_address)
            for c in companies if c.get("status") == DRAFT_STATUS]
