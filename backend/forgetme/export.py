"""CSV export: UTF-8 with a BOM so Excel reads umlauts, comma or semicolon separated."""

import csv
import io

DELIMITERS = {"comma": ",", "semicolon": ";"}

# Spreadsheets run a cell that starts with these as a formula. Sender names come
# from the mail itself, so they are untrusted: prefix such cells with an apostrophe.
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def _safe(value):
    if isinstance(value, str) and value.startswith(_FORMULA_START):
        return "'" + value
    return value


# Export for AI: a short list the user can give to an AI that searches the web for each
# company's privacy contact. Only what that search needs is included. Sender addresses,
# the user's own address, subjects and notes stay out, because they are other people's
# data or private to the user. The last three columns are blank for the AI to fill in.
AI_FIELDS = [
    "domain", "sender_name", "status", "emails",
    "privacy_email", "source_url", "confidence",
]


def to_csv_bytes(rows, fields, delimiter="comma"):
    """Rows (dicts) to CSV bytes. `delimiter` is "comma" or "semicolon"."""
    if delimiter not in DELIMITERS:
        raise ValueError("delimiter must be 'comma' or 'semicolon'")
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fields, delimiter=DELIMITERS[delimiter],
                            extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: _safe(row.get(k, "")) for k in fields})
    return buf.getvalue().encode("utf-8-sig")
