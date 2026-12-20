"""
Header analysis for Gmail Takeout mbox files. Standard library only.

Reads only message HEADERS. Message bodies are read past and discarded,
never parsed or stored. Raw subject lines are used for keyword detection
and are kept only when keep_subjects=True.

Extracted from find_companies.py; behaviour is unchanged except where noted
in the README and covered by backend/tests/test_analysis.py.
"""

import re
from collections import Counter, defaultdict
from datetime import timezone
from email.header import decode_header, make_header
from email.parser import BytesHeaderParser
from email.utils import getaddresses, parseaddr, parsedate_to_datetime

from .domains import PERSONAL_DOMAINS, base_domain, is_esp
from .esp import candidate_domains

# Subject words that suggest an ACCOUNT exists (not just a newsletter).
# Includes common EU languages.
ACCOUNT_WORDS = [
    # English
    "welcome", "verify", "verification", "confirm", "activate", "your account",
    "password", "sign up", "signup", "registration", "registered", "order",
    "receipt", "invoice", "subscription", "booking", "reservation", "login",
    "sign-in", "sign in", "security code", "one-time",
    # German
    "willkommen", "bestätig", "passwort", "konto", "registrierung", "bestellung",
    "rechnung", "anmeldung", "buchung", "abonnement",
    # French
    "bienvenue", "confirmez", "confirmation", "mot de passe", "compte",
    "inscription", "commande", "facture", "réservation",
    # Spanish / Portuguese
    "bienvenido", "bienvenida", "contraseña", "cuenta", "pedido", "factura",
    "reserva", "bem-vindo", "senha", "conta", "encomenda", "fatura",
    # Italian
    "benvenuto", "benvenuta", "conferma", "account", "ordine", "fattura",
    "prenotazione", "iscrizione",
    # Dutch
    "welkom", "bevestig", "wachtwoord", "bestelling", "factuur",
    # Polish / Nordic / other
    "witamy", "hasło", "zamówienie", "faktura", "konto", "velkommen",
    "välkommen", "tervetuloa", "lösenord", "adgangskode", "salasana",
]
ACCOUNT_RE = re.compile("|".join(re.escape(w) for w in ACCOUNT_WORDS), re.IGNORECASE)

# Subject words that suggest a company has confirmed deleting data (a reply to a request).
# Only a hint for the user to read the mail; it is never a conclusion.
CONFIRM_WORDS = [
    "deleted", "erased", "erasure", "deletion", "removed your", "gdpr",
    "gelöscht", "löschung", "datenlöschung",
    "supprimé", "suppression", "effacé",
    "eliminad", "eliminación", "cancellato", "cancellazione", "verwijderd",
]
CONFIRM_RE = re.compile("|".join(re.escape(w) for w in CONFIRM_WORDS), re.IGNORECASE)

_FROM_LINE = b"From "
_BLANK_LINES = (b"\n", b"\r\n")
_CATEGORY_PREFIX = "category "
_FOLD_RE = re.compile(r"\r?\n[ \t]+")


def decode(value):
    """Decode RFC 2047 encoded header text (=?UTF-8?B?...?=) into readable text."""
    if not value:
        return ""
    # Unfold continuation lines (RFC 5322 2.2.3) before decoding.
    text = _FOLD_RE.sub(" ", str(value))
    try:
        return str(make_header(decode_header(text))).strip()
    except Exception:
        return text.strip()


def iter_headers(stream):
    """
    Read an mbox from a binary stream (any iterable of byte lines, such as an
    open file in "rb" mode) and yield one parsed header block per message.

    A message starts at a "From " line that follows a blank line, as in the
    mboxrd convention (body lines that begin with "From " are escaped as
    ">From "). Header lines end at the first blank line; everything after is
    body and is never parsed.
    """
    parser = BytesHeaderParser()
    current = None        # header lines of the open message, or None before the first message
    in_headers = False
    prev_blank = True
    for line in stream:
        if line.startswith(_FROM_LINE) and prev_blank:
            if current is not None:
                yield parser.parsebytes(b"".join(current))
            current = []
            in_headers = True
            prev_blank = False
            continue
        blank = line in _BLANK_LINES
        if in_headers and current is not None:
            if blank:
                in_headers = False
            else:
                current.append(line)
        prev_blank = blank
    if current is not None:
        yield parser.parsebytes(b"".join(current))


def _recipients(headers):
    """Addresses the message was delivered to: Delivered-To if present, else To."""
    values = [decode(v) for v in headers.get_all("Delivered-To") or []]
    if not values:
        values = [decode(v) for v in headers.get_all("To") or []]
    return [addr.lower() for _, addr in getaddresses(values) if addr]


def _message_date(headers):
    """Parsed Date as an aware UTC datetime, or None if missing or invalid."""
    try:
        d = parsedate_to_datetime(headers.get("Date"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None


def _new_stats():
    return {
        "key": "", "domain": "", "via_esp": False,
        "count": 0, "first": None, "last": None, "account_hits": 0,
        "names": Counter(), "senders": Counter(), "subjects": [],
        "to": Counter(), "categories": Counter(),
        "days": Counter(),      # messages received, per UTC day (YYYY-MM-DD)
        "confirm": Counter(),   # received messages whose subject looks like a deletion reply, per day
    }


def _to_addresses(headers):
    """Addresses the message was sent to (To and Cc). Used for Sent mail only."""
    values = [decode(v) for v in (headers.get_all("To") or []) + (headers.get_all("Cc") or [])]
    return [addr.lower() for _, addr in getaddresses(values) if "@" in addr]


class Aggregator:
    """Groups message headers by sending company (base domain)."""

    def __init__(self, my_addresses=(), include_personal=False, keep_subjects=False):
        self.my_addresses = {a.lower() for a in my_addresses}
        self.include_personal = include_personal
        self.keep_subjects = keep_subjects
        self.stats = defaultdict(_new_stats)
        self.total = 0
        self.skipped_sent = 0
        self.skipped_personal = 0
        self.no_sender = 0
        # Sent mail, kept as counts per day only. Used to check that a request went out.
        self.sent_total = 0
        self.sent_addresses = defaultdict(Counter)   # recipient address -> Counter(day)
        self.sent_domains = defaultdict(Counter)     # recipient base domain -> Counter(day)
        self.latest_day = ""                         # newest message date in the export

    def _record_sent(self, headers, day):
        self.sent_total += 1
        if not day:
            return
        for addr in set(_to_addresses(headers)):
            self.sent_addresses[addr][day] += 1
            self.sent_domains[base_domain(addr.split("@", 1)[1])][day] += 1

    def add(self, headers):
        """Count one message, given its parsed header block."""
        self.total += 1

        received = _message_date(headers)
        day = received.date().isoformat() if received is not None else ""
        if day > self.latest_day:
            self.latest_day = day

        labels = decode(headers.get("X-Gmail-Labels", ""))
        label_set = {l.strip().lower() for l in labels.split(",") if l.strip()}
        if "sent" in label_set:
            self.skipped_sent += 1
            self._record_sent(headers, day)
            return

        name, addr = parseaddr(decode(headers.get("From", "")))
        addr = addr.lower()
        if "@" not in addr:
            self.no_sender += 1
            return
        if addr in self.my_addresses:
            self.skipped_sent += 1
            self._record_sent(headers, day)
            return

        domain = base_domain(addr.split("@", 1)[1])
        if domain in PERSONAL_DOMAINS and not self.include_personal:
            self.skipped_personal += 1
            return

        # Mail sent through an ESP: group by the real sender if the headers reveal it,
        # otherwise by ESP domain plus display name so unrelated senders stay apart.
        key, via_esp = domain, False
        if is_esp(domain):
            real = next((d for d in candidate_domains(headers, decode)
                         if not is_esp(d) and d not in PERSONAL_DOMAINS), None)
            if real is not None:
                key = real
            else:
                key, via_esp = f"{domain}|{name or addr}", True

        s = self.stats[key]
        s["key"] = key
        s["domain"] = key if not via_esp else domain
        s["via_esp"] = via_esp
        s["count"] += 1
        if name:
            s["names"][name] += 1
        s["senders"][addr] += 1

        subject = decode(headers.get("Subject", ""))
        if ACCOUNT_RE.search(subject):
            s["account_hits"] += 1
        if day:
            s["days"][day] += 1
            if CONFIRM_RE.search(subject):
                s["confirm"][day] += 1
        if self.keep_subjects and subject and len(s["subjects"]) < 3 and subject not in s["subjects"]:
            s["subjects"].append(subject[:120])

        for to_addr in _recipients(headers):
            s["to"][to_addr] += 1

        for label in label_set:
            if label.startswith(_CATEGORY_PREFIX):
                s["categories"][label[len(_CATEGORY_PREFIX):]] += 1

        d = received
        if d is not None:
            if s["first"] is None or d < s["first"]:
                s["first"] = d
            if s["last"] is None or d > s["last"]:
                s["last"] = d


def company_rows(agg):
    """One dict per company, most likely accounts first, then most email."""
    # Sent recipients grouped by company domain, so each company row can find its own.
    sent_by_domain = defaultdict(dict)
    for addr, days in agg.sent_addresses.items():
        sent_by_domain[base_domain(addr.split("@", 1)[1])][addr] = dict(days)

    rows = []
    for domain, s in agg.stats.items():
        row = {
            "key": s["key"],
            "domain": s["domain"],
            "sender_name": s["names"].most_common(1)[0][0] if s["names"] else "",
            "emails": s["count"],
            "first_seen": s["first"].strftime("%Y-%m-%d") if s["first"] else "",
            "last_seen": s["last"].strftime("%Y-%m-%d") if s["last"] else "",
            "likely_account": "yes" if s["account_hits"] else "",
            "account_signal_emails": s["account_hits"],
            "gmail_category": s["categories"].most_common(1)[0][0] if s["categories"] else "",
            "sent_to_address": "; ".join(a for a, _ in s["to"].most_common(3)),
            "sender_addresses": "; ".join(a for a, _ in s["senders"].most_common(3)),
            "via_esp": "yes" if s["via_esp"] else "",
        }
        if agg.keep_subjects:
            row["example_subjects"] = " | ".join(s["subjects"])
        # Columns for working through the list by hand:
        row.update({"action": "", "request_sent": "", "deadline": "", "status": ""})
        # Internal, never exported: per-day counts for the follow-up checks (followup.py).
        row.update({
            "incoming_days": dict(s["days"]),
            "confirm_days": dict(s["confirm"]),
            "sent_days": dict(agg.sent_domains.get(s["key"], {})),
            "sent_addr_days": sent_by_domain.get(s["key"], {}),
        })
        rows.append(row)

    rows.sort(key=lambda r: (r["likely_account"] != "yes", -r["emails"]))
    return rows
