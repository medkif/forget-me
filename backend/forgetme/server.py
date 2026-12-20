"""
Local web server: the JSON API and the static UI. Standard library only.

Security checks on every request:
  * Host must be the loopback address and port we serve on (stops DNS rebinding).
  * Origin, if sent, must be that same address (stops other websites calling us).
  * Every /api call needs the per-run token (stops anything else on the machine
    that does not know the token).
The mbox is read straight from the request body, streamed through the header
parser, and never written to disk.
"""

import ipaddress
import json
import os
import secrets
import threading
import time
from datetime import date
import socketserver
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from . import __version__
from .analysis import Aggregator, company_rows, iter_headers
from .export import AI_FIELDS, to_csv_bytes
from .imports import MAX_IMPORT_BYTES, build_import_preview, read_ai_csv
from .triage import MAX_BULK_ADDRESSES, MAX_KEY_LENGTH, TriageError, TriageStore
from .drafts import DRAFT_STATUS, MAX_EMAIL_LENGTH, build_drafts, check_name, valid_email
from .view import APP_FIELDS, build_view

# backend/forgetme/server.py -> repo root (or /opt/forgetme in the image) -> frontend/
STATIC_DIR = Path(__file__).resolve().parents[2] / "frontend"
TOKEN_HEADER = "X-Forgetme-Token"
MAX_JSON_BYTES = 64 * 1024
# An import save names up to MAX_BULK_ADDRESSES keys twice (new and expected address).
# A key can hold a non-ASCII sender name: up to 4 UTF-8 bytes a character, plus JSON quoting.
MAX_SEND_TO_BYTES = MAX_BULK_ADDRESSES * 2 * (4 * MAX_KEY_LENGTH + MAX_EMAIL_LENGTH + 16)
PROGRESS_EVERY = 100
HEARTBEAT_SECONDS = 60   # in the desktop app, how often the page tells the server it is still open
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
}
SECURITY_HEADERS = {
    "Content-Security-Policy": ("default-src 'self'; script-src 'self'; style-src 'self'; "
                                "img-src 'self' data:; connect-src 'self'; base-uri 'none'; "
                                "form-action 'none'; frame-ancestors 'none'"),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",   # the token is in the URL on first load
    "Cache-Control": "no-store",
}


class HTTPError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


class IncompleteUpload(Exception):
    pass


def is_loopback(host):
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_bind(host):
    """Loopback is always fine. 0.0.0.0 only inside the container, where Docker's network limits access."""
    if is_loopback(host):
        return
    if host == "0.0.0.0" and os.environ.get("FORGETME_IN_CONTAINER") == "1":
        return
    raise ValueError(f"Refusing to bind {host!r}: use 127.0.0.1 (0.0.0.0 is allowed only "
                     "inside the container with FORGETME_IN_CONTAINER=1)")


def _body_lines(rfile, length):
    """Yield the request body as lines, reading at most `length` bytes from the socket."""
    remaining = length
    while remaining > 0:
        line = rfile.readline(min(remaining, 1 << 16))
        if not line:
            raise IncompleteUpload("connection closed before the whole file arrived")
        remaining -= len(line)
        yield line


class AppState:
    """What one running instance knows. Analysis results live in memory only."""

    def __init__(self, store, token, allowed_hosts, keep_subjects=False, today=None,
                 desktop=False, clock=time.monotonic):
        self.store = store
        self.token = token
        self.allowed_hosts = allowed_hosts          # e.g. {"127.0.0.1:8765", "localhost:8765"}
        self.keep_subjects = keep_subjects
        self.desktop = desktop                      # started by the desktop app: the page can quit it
        self._today = today or date.today
        self._clock = clock
        self._last_seen = clock()                   # last request that carried the token
        self._lock = threading.Lock()               # guards progress and results
        self._analysis_lock = threading.Lock()      # one analysis at a time
        self.progress = {"state": "idle", "messages": 0, "error": ""}
        self.rows = []
        self.total_messages = 0
        self.sent_total = 0
        self.latest_day = ""

    def touch(self):
        """Note that the page is still there. Only requests with the token count."""
        with self._lock:
            self._last_seen = self._clock()

    def idle_seconds(self):
        """How long since the page was last heard from; 0 while an analysis runs."""
        with self._lock:
            if self.progress["state"] == "running":
                return 0
            return max(0, self._clock() - self._last_seen)

    def progress_snapshot(self):
        with self._lock:
            return dict(self.progress)

    def set_progress(self, **kwargs):
        with self._lock:
            self.progress.update(kwargs)

    def analyze(self, rfile, length):
        """Read the mbox body from the request and replace the results when it is complete."""
        if not self._analysis_lock.acquire(blocking=False):
            raise HTTPError(409, "An analysis is already running")
        try:
            self.set_progress(state="running", messages=0, error="")
            agg = Aggregator(keep_subjects=self.keep_subjects)
            for headers in iter_headers(_body_lines(rfile, length)):
                agg.add(headers)
                if agg.total % PROGRESS_EVERY == 0:
                    self.set_progress(messages=agg.total)
            rows = company_rows(agg)
            with self._lock:
                self.rows = rows
                self.total_messages = agg.total
                self.sent_total = agg.sent_total
                self.latest_day = agg.latest_day
                self.progress.update(state="done", messages=agg.total, error="")
        except IncompleteUpload as exc:
            # Keep the previous results; the partial file is not used.
            self.set_progress(state="error", error=str(exc))
            raise HTTPError(400, str(exc))
        except Exception:
            self.set_progress(state="error", error="analysis failed")
            raise
        finally:
            self._analysis_lock.release()

    def companies_view(self):
        with self._lock:
            rows = list(self.rows)
            total = self.total_messages
            sent_total, latest_day = self.sent_total, self.latest_day
        view = build_view(rows, total, self.store.get, self._today(),
                          sent_total=sent_total, latest_day=latest_day)
        fields = APP_FIELDS + (["example_subjects"] if self.keep_subjects else [])
        for company in view["companies"]:
            for key in list(company):
                if key not in fields and key not in ("key", "dormant"):
                    del company[key]
        return view

    def export_csv(self, delimiter):
        view = self.companies_view()
        fields = APP_FIELDS + (["example_subjects"] if self.keep_subjects else [])
        return to_csv_bytes(view["companies"], fields, delimiter)

    def export_ai_csv(self, delimiter):
        # Only the companies decided Delete: the same list the Drafts tab writes letters for.
        view = self.companies_view()
        drafted = [c for c in view["companies"] if c["status"] == DRAFT_STATUS]
        return to_csv_bytes(drafted, AI_FIELDS, delimiter)

    def import_ai_preview(self, data):
        # Nothing is saved: the page shows this and the user ticks what to save.
        rows = read_ai_csv(data)
        return build_import_preview(rows, self.companies_view()["companies"])

    def set_send_to_many(self, addresses, expected):
        """
        Save imported Send to addresses. Every company must still be decided Delete and
        still have the address the preview showed (expected), so an address typed after
        the preview is never replaced. One stale entry changes nothing.
        """
        if not isinstance(addresses, dict) or not isinstance(expected, dict) \
                or set(addresses) != set(expected):
            raise TriageError("addresses and expected must map the same company keys")
        drafted = {c["key"] for c in self.companies_view()["companies"] if c["status"] == DRAFT_STATUS}
        if any(k not in drafted for k in addresses):
            raise TriageError("Some companies are no longer decided Delete. Import the file again.")
        return self.store.set_send_to_many(addresses, expected)

    def set_status_many(self, keys, status):
        """Set one decision for several companies that are in the current results."""
        if not isinstance(keys, list) or any(not isinstance(k, str) for k in keys):
            raise TriageError("keys must be a list of company keys")
        with self._lock:
            known = {row["key"] for row in self.rows}
        unknown = [k for k in keys if k not in known]
        if unknown:
            raise TriageError("Some companies are not in the current results. Upload the export again.")
        return self.store.set_status_many(keys, status)

    def drafts_view(self, name, your_address):
        """One draft per company decided Delete, with the saved recipient and the Gmail link."""
        companies = self.companies_view()["companies"]
        today = self._today().isoformat()
        drafts = build_drafts(companies, lambda key: self.store.get(key)["send_to"], today,
                              name, your_address)
        return {"drafts": drafts}


class Handler(BaseHTTPRequestHandler):
    server_version = "forget-me"
    sys_version = ""

    def log_message(self, fmt, *args):
        pass  # no request log: request paths can contain company keys

    @property
    def state(self):
        return self.server.state

    def do_GET(self):
        self._dispatch("GET")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_POST(self):
        self._dispatch("POST")

    def _dispatch(self, method):
        try:
            if self.headers.get("Host") not in self.state.allowed_hosts:
                raise HTTPError(403, "Host not allowed")
            parts = urlsplit(self.path)
            if parts.path.startswith("/api/"):
                origin = self.headers.get("Origin")
                if origin is not None and origin not in {f"http://{h}" for h in self.state.allowed_hosts}:
                    raise HTTPError(403, "Origin not allowed")
                if not self._token_ok():
                    raise HTTPError(401, "Missing or wrong token")
                self.state.touch()
                return self._api(method, parts.path, parse_qs(parts.query))
            if method != "GET":
                raise HTTPError(405, "Method not allowed")
            return self._static(parts.path)
        except HTTPError as err:
            self._send_json(err.status, {"error": err.message})
        except (TriageError, ValueError) as err:
            self._send_json(400, {"error": str(err)})
        except Exception:
            # Never drop the connection without an answer; keep the detail out of the response.
            self._send_json(500, {"error": "Internal error"})

    def _token_ok(self):
        # Headers arrive as latin-1 text. Compare bytes, because compare_digest
        # raises on non-ASCII str, and a bad header must get a 401, not a crash.
        supplied = self.headers.get(TOKEN_HEADER, "").encode("latin-1", "replace")
        return secrets.compare_digest(supplied, self.state.token.encode("ascii"))

    def _api(self, method, path, query):
        if method == "GET" and path == "/api/app":
            return self._send_json(200, {"desktop": self.state.desktop, "version": __version__,
                                         "heartbeat_seconds": HEARTBEAT_SECONDS})
        if method == "POST" and path == "/api/quit" and self.state.desktop:
            if self.state.progress_snapshot()["state"] == "running":
                raise HTTPError(409, "Wait for the file to finish, then quit")
            # Answer first, then stop: shutdown() waits for serve_forever, so it runs elsewhere.
            self._send_json(200, {"stopping": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return None
        if method == "GET" and path == "/api/progress":
            return self._send_json(200, self.state.progress_snapshot())
        if method == "GET" and path == "/api/companies":
            return self._send_json(200, self.state.companies_view())
        if method == "POST" and path == "/api/analyze":
            length = self.headers.get("Content-Length")
            if length is None:
                raise HTTPError(411, "Content-Length is required")
            try:
                length = int(length)
            except ValueError:
                raise HTTPError(400, "Bad Content-Length")
            if length < 0:
                raise HTTPError(400, "Bad Content-Length")
            self.state.analyze(self.rfile, length)
            return self._send_json(200, self.state.progress_snapshot())
        if method == "GET" and path in ("/api/export", "/api/export-ai"):
            delimiter = (query.get("delimiter") or ["comma"])[0]
            if delimiter not in ("comma", "semicolon"):
                raise HTTPError(400, "delimiter must be comma or semicolon")
            if path == "/api/export":
                data, filename = self.state.export_csv(delimiter), "companies.csv"
            else:
                data, filename = self.state.export_ai_csv(delimiter), "privacy-email-search.csv"
            return self._send(200, "text/csv; charset=utf-8", data,
                              extra={"Content-Disposition": f'attachment; filename="{filename}"'})
        if method == "POST" and path == "/api/import-ai":
            data = self._read_body(MAX_IMPORT_BYTES)
            return self._send_json(200, self.state.import_ai_preview(data))
        if method == "PUT" and path == "/api/send-to":
            body = self._read_json(MAX_SEND_TO_BYTES)
            if not isinstance(body, dict) or set(body) != {"addresses", "expected"}:
                raise HTTPError(400, "Body must be an object with addresses and expected")
            count = self.state.set_send_to_many(body["addresses"], body["expected"])
            return self._send_json(200, {"updated": count})
        if method == "GET" and path == "/api/drafts":
            name = check_name((query.get("name") or [""])[0])
            your_address = ((query.get("email") or [""])[0]).strip()
            if your_address and not valid_email(your_address):
                raise HTTPError(400, "email must be an email address")
            return self._send_json(200, self.state.drafts_view(name, your_address))
        if method == "PUT" and path == "/api/triage":
            body = self._read_json()
            if not isinstance(body, dict) or set(body) != {"keys", "status"}:
                raise HTTPError(400, "Body must be an object with keys and status")
            count = self.state.set_status_many(body["keys"], body["status"])
            return self._send_json(200, {"updated": count})
        if method == "PUT" and path.startswith("/api/triage/"):
            key = unquote(path[len("/api/triage/"):])
            body = self._read_json()
            allowed = {"status", "notes", "request_sent", "send_to"}
            if not isinstance(body, dict) or set(body) - allowed:
                raise HTTPError(400, "Body must be an object with status, notes, request_sent and/or send_to")
            record = self.state.store.update(key, **body)
            return self._send_json(200, record)
        raise HTTPError(404, "Not found")

    def _read_body(self, limit):
        try:
            length = int(self.headers.get("Content-Length", "-1"))
        except ValueError:
            raise HTTPError(400, "Bad Content-Length")
        if length < 0:
            raise HTTPError(411, "Content-Length is required")
        if length > limit:
            raise HTTPError(413, "Request too large")
        return self.rfile.read(length)

    def _read_json(self, limit=MAX_JSON_BYTES):
        body = self._read_body(limit)
        try:
            return json.loads(body.decode("utf-8") or "null")
        except ValueError:
            raise HTTPError(400, "Body is not valid JSON")

    def _static(self, path):
        name = "index.html" if path in ("", "/") else path.lstrip("/")
        static_dir = self.server.static_dir
        allowed = {p.name for p in static_dir.iterdir() if p.is_file()} if static_dir.is_dir() else set()
        if name not in allowed:
            raise HTTPError(404, "Not found")
        data = (static_dir / name).read_bytes()
        content_type = CONTENT_TYPES.get(Path(name).suffix, "application/octet-stream")
        self._send(200, content_type, data)

    def _send_json(self, status, obj):
        self._send(status, "application/json; charset=utf-8",
                   json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def _send(self, status, content_type, data, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        for k, v in SECURITY_HEADERS.items():
            self.send_header(k, v)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def server_bind(self):
        # HTTPServer.server_bind looks up this computer's name (socket.getfqdn), which
        # nothing here uses. The lookup can take many seconds on some systems, and with
        # 0.0.0.0 it asks name servers about this machine. Bind without it.
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = host
        self.server_port = port


def make_server(host, port, data_dir, token=None, public_port=None, keep_subjects=False,
                static_dir=STATIC_DIR, today=None, desktop=False, clock=time.monotonic):
    """Build the server without starting it. Tests pass port=0 and read the real port back."""
    check_bind(host)
    server = Server((host, port), Handler)
    public_port = public_port or server.server_address[1]
    store = TriageStore(Path(data_dir) / "triage.json")
    server.state = AppState(
        store=store,
        token=token or secrets.token_urlsafe(24),
        allowed_hosts={f"127.0.0.1:{public_port}", f"localhost:{public_port}"},
        keep_subjects=keep_subjects,
        today=today,
        desktop=desktop,
        clock=clock,
    )
    server.static_dir = Path(static_dir)
    return server
