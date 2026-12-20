"""
Import the AI's privacy-email file: the Export for AI file, with privacy_email filled in.

The file comes back from an outside AI, so it is untrusted input. It is read in memory and
never stored. Nothing is saved here: this builds a preview, and the user ticks the
addresses to save. Only domain, sender_name and privacy_email are used; source_url and
confidence are read past.
"""

import csv
import io

from .drafts import DRAFT_STATUS, valid_email
from .export import _FORMULA_START, AI_FIELDS
from .triage import MAX_BULK_ADDRESSES

MAX_IMPORT_BYTES = 1024 * 1024
MAX_IMPORT_ROWS = MAX_BULK_ADDRESSES   # so every offered row can be saved in one go
MAX_SHOWN_LENGTH = 100   # how much of an untrusted cell is echoed back in a skip reason

SKIP_NOT_EMAIL = "Not a valid email address."
SKIP_UNKNOWN = "Not a company decided Delete in the current results."
SKIP_AMBIGUOUS = "Matches more than one company. Type this address in the Send to field yourself."
SKIP_DUPLICATE = "This company is listed more than once in the file. Only the first row is used."
SKIP_COLUMNS = "This row does not have the same columns as the header."


class CsvImportError(ValueError):
    """The file as a whole cannot be read."""


def _unguard(value):
    """Undo the export's formula guard: a leading apostrophe before =, +, -, @ and so on."""
    value = value.strip()
    if value.startswith("'") and value[1:].startswith(_FORMULA_START):
        return value[1:]
    return value


def _shown(value):
    value = value.strip()
    return value if len(value) <= MAX_SHOWN_LENGTH else value[:MAX_SHOWN_LENGTH] + "…"


def _delimiter_for(header_line):
    for delimiter in (",", ";"):
        cells = next(csv.reader([header_line], delimiter=delimiter), [])
        if [c.strip() for c in cells] == AI_FIELDS:
            return delimiter
    raise CsvImportError("The file's columns are not the ones the app exported. The first line must be: "
                         + ",".join(AI_FIELDS))


def read_ai_csv(data):
    """
    The data rows of the AI's file, as a list of (line number, dict of AI_FIELDS).
    Comma or semicolon separated, with or without a BOM. Blank lines are left out.
    Rows with the wrong number of cells come back as (line number, None).
    """
    if len(data) > MAX_IMPORT_BYTES:
        raise CsvImportError(f"The file is larger than {MAX_IMPORT_BYTES // 1024} KB.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise CsvImportError("The file is not UTF-8 text. Save it as a CSV file in UTF-8.")
    if "\0" in text:
        raise CsvImportError("The file is not a CSV text file.")
    lines = text.splitlines()
    if not lines:
        raise CsvImportError("The file is empty.")
    delimiter = _delimiter_for(lines[0])

    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    rows = []
    try:
        next(reader)   # the header, checked above
        for cells in reader:
            if not any(c.strip() for c in cells):
                continue
            if len(rows) >= MAX_IMPORT_ROWS:
                raise CsvImportError(f"The file has more than {MAX_IMPORT_ROWS} rows.")
            line = reader.line_num
            rows.append((line, dict(zip(AI_FIELDS, cells)) if len(cells) == len(AI_FIELDS) else None))
    except csv.Error as err:
        raise CsvImportError(f"Line {reader.line_num} of the file cannot be read: {err}.")
    return rows


def build_import_preview(rows, companies):
    """
    rows: from read_ai_csv().
    companies: every company in the current results, each with key, domain, sender_name,
    status and send_to. A row is matched on domain and sender name, or on the domain alone
    if only one company in the results has it. Mail sent through an email service shares
    one domain between companies, so all of them are counted, not only those decided
    Delete. A match that is not decided Delete is skipped.

    Returns {"rows": [...], "skipped": [...], "no_address": [...], "unchanged": n}:
    rows are addresses to offer, each with action "add" (no address saved yet) or
    "replace" (a different one is saved); skipped are rows that cannot be used;
    no_address are domains the AI found nothing for; unchanged counts rows whose
    address is already saved.
    """
    by_pair, by_domain = {}, {}
    for c in companies:
        domain = c["domain"].lower()
        by_pair.setdefault((domain, c["sender_name"]), []).append(c)
        by_domain.setdefault(domain, []).append(c)

    offered, skipped, no_address, unchanged, seen = [], [], [], 0, set()

    def skip(line, domain, reason):
        skipped.append({"line": line, "domain": _shown(domain), "reason": reason})

    for line, row in rows:
        if row is None:
            skip(line, "", SKIP_COLUMNS)
            continue
        domain = _unguard(row["domain"])
        name = _unguard(row["sender_name"])
        address = row["privacy_email"].strip()
        if not address:
            no_address.append(_shown(domain))
            continue
        if not valid_email(address):
            skip(line, domain, SKIP_NOT_EMAIL)
            continue
        matches = by_pair.get((domain.lower(), name)) or by_domain.get(domain.lower(), [])
        if not matches:
            skip(line, domain, SKIP_UNKNOWN)
            continue
        if len(matches) > 1:
            skip(line, domain, SKIP_AMBIGUOUS)
            continue
        company = matches[0]
        if company.get("status") != DRAFT_STATUS:
            skip(line, domain, SKIP_UNKNOWN)
            continue
        if company["key"] in seen:
            skip(line, domain, SKIP_DUPLICATE)
            continue
        seen.add(company["key"])
        current = company.get("send_to") or ""
        if current.lower() == address.lower():
            unchanged += 1
            continue
        offered.append({
            "key": company["key"],
            "domain": company["domain"],
            "company": company["sender_name"],
            "current": current,
            "address": address,
            "action": "replace" if current else "add",
        })
    return {"rows": offered, "skipped": skipped, "no_address": no_address, "unchanged": unchanged}
