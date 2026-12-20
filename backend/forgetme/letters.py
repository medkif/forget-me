"""
GDPR request letters: a Python port of frontend/letters.js.

The wording must stay identical to frontend/letters.js. backend/tests/test_letters.py runs
both on the same synthetic companies and fails if they differ, so change both or neither.
"""

NAME_PLACEHOLDER = "[Your full name]"
LETTER_TYPES = ("erasure", "access")


def letter_subject(letter_type):
    if letter_type == "access":
        return "Subject access request under GDPR Article 15"
    return "Request for erasure of personal data under GDPR Article 17"


def _split_addresses(value):
    return [a.strip() for a in str(value or "").split(";") if a.strip()]


def _company_name(company):
    return (company.get("sender_name") or "").strip() or company.get("domain") or "your company"


def _address_block(company):
    addresses = _split_addresses(company.get("sent_to_address"))
    if not addresses:
        return ["My email address: [your email address]"]
    if len(addresses) == 1:
        intro = "You have sent email to me at this address, which you can use to find my records:"
    else:
        intro = "You have sent email to me at these addresses, which you can use to find my records:"
    return [intro] + [f"  - {a}" for a in addresses]


def letter_body(letter_type, company, today):
    """
    company: dict with sender_name, domain and sent_to_address (your addresses, ";"-separated).
    today: "YYYY-MM-DD" text, passed in so the output is predictable.
    The name placeholder is left in place; the caller replaces it.
    """
    if letter_type not in LETTER_TYPES:
        raise ValueError("letter_type must be 'erasure' or 'access'")
    greeting = f"Dear {_company_name(company)} data protection team,"
    identity = _address_block(company)
    closing = [
        "Under Article 12(3) of the GDPR, please respond without undue delay and in any "
        "event within one month of receiving this request.",
        "",
        "If you need more information to confirm my identity, please tell me what you need. "
        "Please do not ask for more than is necessary to identify me.",
        "",
        "Kind regards,",
        NAME_PLACEHOLDER,
        today,
    ]

    if letter_type == "access":
        request = [
            "I am making a subject access request under Article 15 of the General Data "
            "Protection Regulation (GDPR).",
            "",
            *identity,
            "",
            "Please send me:",
            "  - a copy of all personal data you hold about me;",
            "  - the purposes for which you process it;",
            "  - the categories of personal data concerned;",
            "  - the recipients or categories of recipients you have shared it with;",
            "  - how long you will keep it, or how that period is decided;",
            "  - where you obtained it, if not from me;",
            "  - whether you use it for automated decision-making, including profiling.",
        ]
    else:
        request = [
            "I am asking you to erase all personal data you hold about me, under Article 17 "
            "of the General Data Protection Regulation (GDPR).",
            "",
            *identity,
            "",
            "Please also:",
            "  - confirm in writing once my data has been erased;",
            "  - tell any recipients you have shared my data with about this request (Article 19);",
            "  - stop using my data for direct marketing (Article 21(3)).",
        ]

    return "\n".join([greeting, "", *request, "", *closing])
