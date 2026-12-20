"""
Triage state: what you decided for each company, kept apart from the mbox.

Stored as one JSON file (default /data/triage.json in the container). Keyed by
company key, so decisions survive re-running the analysis. Writes are atomic.
"""

import calendar
import json
import os
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path

from .drafts import valid_email

STATUSES = ("Delete", "Access request", "Keep", "Ignore")
SCHEMA_VERSION = 1
MAX_KEY_LENGTH = 300
MAX_NOTES_LENGTH = 2000
MAX_BULK_KEYS = 500
MAX_BULK_ADDRESSES = 2000   # an imported AI file can fill this many Send to fields at once


class TriageError(ValueError):
    """Bad input, or a state file we refuse to overwrite."""


def deadline_for(request_sent):
    """One calendar month after the request date, clamped to the month's last day."""
    month = request_sent.month + 1
    year = request_sent.year + (month - 1) // 12
    month = (month - 1) % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(request_sent.day, last_day))


def _parse_date(text):
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise TriageError("request_sent must be a date in YYYY-MM-DD form")


class TriageStore:
    def __init__(self, path):
        self.path = Path(path)
        self._data = self._load()

    def _load(self):
        if not self.path.exists():
            return {"schema_version": SCHEMA_VERSION, "companies": {}}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            # Never overwrite a file we cannot read: it may hold the user's decisions.
            raise TriageError(f"Cannot read {self.path}; fix or move it. It was not overwritten.")
        if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION \
                or not isinstance(data.get("companies"), dict):
            raise TriageError(f"Unsupported triage file format in {self.path}; it was not overwritten.")
        return data

    def get(self, key):
        """The saved decision for a company, or an empty one. Includes the computed deadline."""
        record = dict(self._data["companies"].get(key, {}))
        record.setdefault("status", "")
        record.setdefault("notes", "")
        record.setdefault("request_sent", "")
        record.setdefault("send_to", "")
        record["deadline"] = ""
        if record["request_sent"]:
            record["deadline"] = deadline_for(_parse_date(record["request_sent"])).isoformat()
        return record

    def all(self):
        return {key: self.get(key) for key in self._data["companies"]}

    def update(self, key, **fields):
        """
        Change some fields for one company. Pass only the fields to change.
        An empty string clears a field.
        """
        if not isinstance(key, str) or not key or len(key) > MAX_KEY_LENGTH:
            raise TriageError("Invalid company key")
        allowed = {"status", "notes", "request_sent", "send_to"}
        unknown = set(fields) - allowed
        if unknown:
            raise TriageError(f"Unknown fields: {', '.join(sorted(unknown))}")

        record = dict(self._data["companies"].get(key, {}))
        if "status" in fields:
            status = fields["status"] or ""
            if status and status not in STATUSES:
                raise TriageError("status must be one of: " + ", ".join(STATUSES))
            record["status"] = status
        if "notes" in fields:
            notes = fields["notes"] or ""
            if not isinstance(notes, str) or len(notes) > MAX_NOTES_LENGTH:
                raise TriageError(f"notes must be text of at most {MAX_NOTES_LENGTH} characters")
            record["notes"] = notes
        if "request_sent" in fields:
            value = fields["request_sent"] or ""
            if value:
                _parse_date(value)
            record["request_sent"] = value
        if "send_to" in fields:
            value = (fields["send_to"] or "").strip()
            if value and not valid_email(value):
                raise TriageError("send_to must be an email address")
            record["send_to"] = value
        record["updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        self._data["companies"][key] = record
        self._save()
        return self.get(key)

    def set_status_many(self, keys, status):
        """
        Set the same decision for several companies, saved in one write. An empty status
        clears it. Every key is checked first: one bad key changes nothing.
        Returns the number of companies changed.
        """
        if not isinstance(keys, list) or not keys or len(keys) > MAX_BULK_KEYS:
            raise TriageError(f"keys must be a list of 1 to {MAX_BULK_KEYS} company keys")
        if not all(isinstance(k, str) and k and len(k) <= MAX_KEY_LENGTH for k in keys):
            raise TriageError("Invalid company key")
        if not isinstance(status, str) or (status and status not in STATUSES):
            raise TriageError("status must be one of: " + ", ".join(STATUSES))

        keys = list(dict.fromkeys(keys))
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for key in keys:
            record = dict(self._data["companies"].get(key, {}))
            record["status"] = status
            record["updated"] = stamp
            self._data["companies"][key] = record
        self._save()
        return len(keys)

    def set_send_to_many(self, addresses, expected=None):
        """
        Save a Send to address for several companies in one write: addresses maps company
        key to address. expected, if given, maps the same keys to the address that must be
        saved now ("" for none), so an address changed since the import preview is never
        replaced. Every entry is checked first: one bad or stale entry changes nothing.
        Returns the number of companies changed.
        """
        if not isinstance(addresses, dict) or not addresses or len(addresses) > MAX_BULK_ADDRESSES:
            raise TriageError(f"addresses must map 1 to {MAX_BULK_ADDRESSES} company keys to addresses")
        cleaned = {}
        for key, value in addresses.items():
            if not isinstance(key, str) or not key or len(key) > MAX_KEY_LENGTH:
                raise TriageError("Invalid company key")
            if not isinstance(value, str) or not valid_email(value.strip()):
                raise TriageError("send_to must be an email address")
            cleaned[key] = value.strip()
        if expected is not None:
            if not isinstance(expected, dict) or set(expected) != set(cleaned):
                raise TriageError("expected must name the same company keys as addresses")
            for key, value in expected.items():
                if not isinstance(value, str) or self.get(key)["send_to"] != value.strip():
                    raise TriageError("Some Send to addresses changed after the import was checked. "
                                      "Nothing was saved. Import the file again.")

        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for key, value in cleaned.items():
            record = dict(self._data["companies"].get(key, {}))
            record["send_to"] = value
            record["updated"] = stamp
            self._data["companies"][key] = record
        self._save()
        return len(cleaned)

    def _save(self):
        """Write to a temp file in the same folder, then rename over the old file."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self._data, indent=2, sort_keys=True, ensure_ascii=False)
        fd, tmp = tempfile.mkstemp(dir=str(self.path.parent), prefix=".triage-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
            if os.name == "posix":
                os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
