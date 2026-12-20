"""
HTTP-level tests: a real server on an ephemeral loopback port, real requests.
Synthetic mail only; data and static files live in temporary folders.
"""

import http.client
import json
import os
import socket
import tempfile
import threading
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from forgetme.server import TOKEN_HEADER, check_bind, make_server
from synth import mbox, message, standard

TODAY = date(2026, 12, 12)


class ServerTestCase(unittest.TestCase):
    keep_subjects = False

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.data_dir = root / "data"
        self.static_dir = root / "static"
        self.static_dir.mkdir()
        (self.static_dir / "index.html").write_text("<!doctype html><p>ui</p>", encoding="utf-8")
        (self.static_dir / "app.js").write_text("console.log(1);", encoding="utf-8")
        self.server = make_server("127.0.0.1", 0, self.data_dir, token="test-token",
                                  static_dir=self.static_dir, today=lambda: TODAY,
                                  keep_subjects=self.keep_subjects)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(5)
        self._tmp.cleanup()

    def request(self, method, path, body=None, headers=None, token=True, skip_host=False):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        hdrs = dict(headers or {})
        if token and path.startswith("/api/"):
            hdrs.setdefault(TOKEN_HEADER, "test-token")
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        # putrequest/putheader (not request()) so the Host header can be omitted or replaced on 3.9.
        conn.putrequest(method, path, skip_host=skip_host, skip_accept_encoding=True)
        for name, value in hdrs.items():
            conn.putheader(name, value)
        if body is not None and "Content-Length" not in hdrs:
            conn.putheader("Content-Length", str(len(body)))
        conn.endheaders(message_body=body)
        resp = conn.getresponse()
        data = resp.read()
        result = (resp.status, dict(resp.getheaders()), data)
        conn.close()
        return result

    def upload(self, data):
        return self.request("POST", "/api/analyze", body=data,
                            headers={"Content-Type": "application/octet-stream",
                                     "Content-Length": str(len(data))})

    def sample_mbox(self):
        return mbox(
            message(standard(sender="Shop <orders@shop.test>", subject="Welcome to Shop",
                             date="Mon, 01 Jan 2024 10:00:00 +0000", labels="Inbox")),
            message(standard(sender="Shop <orders@shop.test>", subject="Your receipt",
                             date="Thu, 05 Jun 2025 10:00:00 +0000", labels="Inbox")),
            message(standard(sender="Old <hi@old.test>", subject="Hello",
                             date="Sat, 01 Feb 2020 10:00:00 +0000", labels="Inbox")),
        )


class SecurityTests(ServerTestCase):
    def test_wrong_host_is_refused(self):
        status, _, _ = self.request("GET", "/", headers={"Host": "evil.test"}, skip_host=True)
        self.assertEqual(status, 403)

    def test_cross_site_origin_is_refused(self):
        status, _, _ = self.request("GET", "/api/companies",
                                    headers={"Origin": "http://evil.test"})
        self.assertEqual(status, 403)

    def test_same_origin_is_allowed(self):
        status, _, _ = self.request("GET", "/api/companies",
                                    headers={"Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual(status, 200)

    def test_api_requires_token(self):
        status, _, _ = self.request("GET", "/api/companies", token=False)
        self.assertEqual(status, 401)

    def test_wrong_token_is_refused(self):
        status, _, _ = self.request("GET", "/api/companies", headers={TOKEN_HEADER: "nope"}, token=False)
        self.assertEqual(status, 401)

    def test_non_ascii_token_gets_401_not_a_crash(self):
        # Send raw UTF-8 bytes, as a browser would for a token copied with an ellipsis.
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=10)
        sock.sendall((f"GET /api/companies HTTP/1.0\r\nHost: 127.0.0.1:{self.port}\r\n").encode()
                     + f"{TOKEN_HEADER}: \u2026 caf\u00e9\r\n\r\n".encode("utf-8"))
        reply = sock.recv(4096)
        sock.close()
        self.assertIn(b" 401 ", reply.split(b"\r\n", 1)[0])

    def test_drive_by_post_without_token_cannot_upload(self):
        status, _, _ = self.request("POST", "/api/analyze", body=self.sample_mbox(),
                                    headers={"Content-Length": "10", "Origin": "http://evil.test"},
                                    token=False)
        self.assertEqual(status, 403)

    def test_security_headers_present(self):
        _, headers, _ = self.request("GET", "/")
        self.assertIn("default-src 'self'", headers["Content-Security-Policy"])
        self.assertEqual(headers["Referrer-Policy"], "no-referrer")
        self.assertEqual(headers["Cache-Control"], "no-store")


class StaticTests(ServerTestCase):
    def test_index_is_served(self):
        status, headers, data = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"ui", data)
        self.assertTrue(headers["Content-Type"].startswith("text/html"))

    def test_asset_is_served_with_js_type(self):
        status, headers, _ = self.request("GET", "/app.js")
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("text/javascript"))

    def test_unknown_and_traversal_paths_are_404(self):
        for path in ("/nope.html", "/../server.py", "/%2e%2e/secret", "/index.html/x"):
            status, _, _ = self.request("GET", path)
            self.assertEqual(status, 404, path)

    def test_post_to_static_is_405(self):
        status, _, _ = self.request("POST", "/", body=b"x", headers={"Content-Length": "1"})
        self.assertEqual(status, 405)


class AnalyzeTests(ServerTestCase):
    def test_upload_builds_companies_and_summary(self):
        status, _, data = self.upload(self.sample_mbox())
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["state"], "done")

        status, _, data = self.request("GET", "/api/companies")
        view = json.loads(data)
        self.assertEqual(view["summary"]["messages"], 3)
        self.assertEqual(view["summary"]["companies"], 2)
        self.assertEqual(view["summary"]["likely_accounts"], 1)   # "Welcome" and "receipt"
        domains = [c["domain"] for c in view["companies"]]
        self.assertEqual(domains[0], "shop.test")

    def test_dormant_flag_uses_two_years_before_today(self):
        self.upload(self.sample_mbox())
        _, _, data = self.request("GET", "/api/companies")
        view = json.loads(data)
        by_domain = {c["domain"]: c for c in view["companies"]}
        self.assertEqual(view["summary"]["dormant_before"], "2024-12-12")
        self.assertEqual(by_domain["old.test"]["dormant"], "yes")
        self.assertEqual(by_domain["shop.test"]["dormant"], "")
        self.assertEqual(view["summary"]["dormant"], 1)

    def test_subjects_are_not_returned_by_default(self):
        self.upload(self.sample_mbox())
        _, _, data = self.request("GET", "/api/companies")
        self.assertNotIn("example_subjects", json.loads(data)["companies"][0])
        self.assertNotIn(b"Your receipt", data)

    def test_missing_content_length_is_refused(self):
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=10)
        sock.sendall((f"POST /api/analyze HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n"
                      f"{TOKEN_HEADER}: test-token\r\n\r\n").encode())
        reply = sock.recv(4096)
        sock.close()
        self.assertIn(b" 411 ", reply.split(b"\r\n", 1)[0])

    def test_truncated_upload_is_rejected_and_old_results_kept(self):
        self.upload(self.sample_mbox())
        data = self.sample_mbox()
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=10)
        sock.sendall((f"POST /api/analyze HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n"
                      f"{TOKEN_HEADER}: test-token\r\nContent-Length: {len(data) + 500}\r\n\r\n").encode())
        sock.sendall(data[:100])
        sock.shutdown(socket.SHUT_WR)
        reply = b""
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            reply += chunk
        sock.close()
        self.assertIn(b" 400 ", reply.split(b"\r\n", 1)[0])

        _, _, body = self.request("GET", "/api/companies")
        self.assertEqual(json.loads(body)["summary"]["messages"], 3)
        _, _, prog = self.request("GET", "/api/progress")
        self.assertEqual(json.loads(prog)["state"], "error")

    def test_second_analysis_while_one_runs_is_refused(self):
        self.server.state._analysis_lock.acquire()
        try:
            status, _, _ = self.upload(self.sample_mbox())
        finally:
            self.server.state._analysis_lock.release()
        self.assertEqual(status, 409)

    def test_progress_reports_done(self):
        self.upload(self.sample_mbox())
        _, _, data = self.request("GET", "/api/progress")
        progress = json.loads(data)
        self.assertEqual(progress["state"], "done")
        self.assertEqual(progress["messages"], 3)


class TriageApiTests(ServerTestCase):
    def test_triage_round_trip_and_deadline(self):
        self.upload(self.sample_mbox())
        status, _, data = self.request("PUT", "/api/triage/shop.test",
                                       body={"status": "Delete", "notes": "old shop",
                                             "request_sent": "2026-01-31"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["deadline"], "2026-02-28")

        _, _, data = self.request("GET", "/api/companies")
        shop = [c for c in json.loads(data)["companies"] if c["domain"] == "shop.test"][0]
        self.assertEqual(shop["status"], "Delete")
        self.assertEqual(shop["notes"], "old shop")
        self.assertEqual(shop["deadline"], "2026-02-28")

    def test_triage_survives_reanalysis_and_restart(self):
        self.upload(self.sample_mbox())
        self.request("PUT", "/api/triage/shop.test", body={"status": "Keep"})
        self.upload(self.sample_mbox())
        self.assertEqual(TriageStoreProbe(self.data_dir).get("shop.test")["status"], "Keep")

    def test_bad_triage_input_is_400(self):
        self.upload(self.sample_mbox())
        status, _, _ = self.request("PUT", "/api/triage/shop.test", body={"status": "Maybe"})
        self.assertEqual(status, 400)
        status, _, _ = self.request("PUT", "/api/triage/shop.test", body={"domain": "x"})
        self.assertEqual(status, 400)
        status, _, _ = self.request("PUT", "/api/triage/shop.test", body=b"not json",
                                    headers={"Content-Length": "8"})
        self.assertEqual(status, 400)

    def test_unknown_api_path_is_404(self):
        status, _, _ = self.request("GET", "/api/whatever")
        self.assertEqual(status, 404)


class BulkTriageTests(ServerTestCase):
    def companies(self):
        _, _, data = self.request("GET", "/api/companies")
        return {c["domain"]: c for c in json.loads(data)["companies"]}

    def test_mark_several_companies_in_one_request(self):
        self.upload(self.sample_mbox())
        self.upload(mbox(
            message(standard(sender="Shop <orders@shop.test>", subject="Hi", labels="Inbox")),
            message(standard(sender="Old <hi@old.test>", subject="Hi", labels="Inbox")),
        ))
        status, _, data = self.request("PUT", "/api/triage",
                                       body={"keys": ["shop.test", "old.test"], "status": "Delete"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data), {"updated": 2})
        companies = self.companies()
        self.assertEqual(companies["shop.test"]["status"], "Delete")
        self.assertEqual(companies["old.test"]["status"], "Delete")

    def test_empty_status_clears_the_decision(self):
        self.upload(self.sample_mbox())
        self.request("PUT", "/api/triage", body={"keys": ["shop.test"], "status": "Keep"})
        self.request("PUT", "/api/triage", body={"keys": ["shop.test"], "status": ""})
        self.assertEqual(self.companies()["shop.test"]["status"], "")

    def test_one_unknown_company_changes_nothing(self):
        self.upload(self.sample_mbox())
        status, _, _ = self.request("PUT", "/api/triage",
                                    body={"keys": ["shop.test", "not-in-export.test"], "status": "Delete"})
        self.assertEqual(status, 400)
        self.assertEqual(self.companies()["shop.test"]["status"], "")

    def test_bad_bulk_bodies_are_400(self):
        self.upload(self.sample_mbox())
        bad_bodies = [
            {"keys": ["shop.test"]},                             # no status
            {"keys": ["shop.test"], "status": "Maybe"},          # unknown decision
            {"keys": "shop.test", "status": "Delete"},           # not a list
            {"keys": [{"x": 1}], "status": "Delete"},            # not text
            {"keys": [], "status": "Delete"},                    # nothing selected
            {"keys": ["shop.test"], "status": "Delete", "notes": "x"},
        ]
        for body in bad_bodies:
            status, _, _ = self.request("PUT", "/api/triage", body=body)
            self.assertEqual(status, 400, body)

    def test_bulk_needs_the_token(self):
        self.upload(self.sample_mbox())
        status, _, _ = self.request("PUT", "/api/triage", body={"keys": ["shop.test"], "status": "Delete"},
                                    token=False)
        self.assertEqual(status, 401)


class SentFollowUpApiTests(ServerTestCase):
    def test_request_and_sent_mail_show_in_the_company_view(self):
        self.upload(mbox(
            message(standard(sender="Me <me@example.test>", subject="Privacy request", to="privacy@shop.test",
                             date="Mon, 01 Jul 2024 10:00:00 +0000", labels="Sent")),
            message(standard(sender="Shop <orders@shop.test>", subject="Your data has been deleted",
                             date="Wed, 10 Jul 2024 10:00:00 +0000", labels="Inbox")),
        ))
        self.request("PUT", "/api/triage/shop.test",
                     body={"status": "Delete", "request_sent": "2024-07-01", "send_to": "privacy@shop.test"})
        _, _, data = self.request("GET", "/api/companies")
        shop = [c for c in json.loads(data)["companies"] if c["domain"] == "shop.test"][0]
        self.assertEqual(shop["sent_check"], "Sent to privacy@shop.test on 2024-07-01.")
        self.assertEqual(shop["after_request"], 1)
        self.assertIn("deletion reply", shop["follow_up"])
        self.assertNotIn("sent_addr_days", shop)
        self.assertNotIn("incoming_days", shop)

    def test_follow_up_fields_are_in_the_csv(self):
        self.upload(self.sample_mbox())
        _, _, data = self.request("GET", "/api/export?delimiter=comma")
        header = data.decode("utf-8-sig").splitlines()[0]
        self.assertIn("sent_check", header.split(","))
        self.assertIn("follow_up", header.split(","))


class ExportTests(ServerTestCase):
    def test_export_comma_and_semicolon(self):
        self.upload(self.sample_mbox())
        status, headers, data = self.request("GET", "/api/export?delimiter=comma")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("companies.csv", headers["Content-Disposition"])
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))
        self.assertIn(b"domain,sender_name,emails", data)

        _, _, semi = self.request("GET", "/api/export?delimiter=semicolon")
        self.assertIn(b"domain;sender_name;emails", semi)

    def test_bad_delimiter_is_400(self):
        status, _, _ = self.request("GET", "/api/export?delimiter=tab")
        self.assertEqual(status, 400)

    def test_export_includes_triage(self):
        self.upload(self.sample_mbox())
        self.request("PUT", "/api/triage/shop.test", body={"status": "Access request"})
        _, _, data = self.request("GET", "/api/export")
        self.assertIn(b"Access request", data)


class DraftsTests(ServerTestCase):
    def setUp(self):
        super().setUp()
        self.upload(self.sample_mbox())
        self.request("PUT", "/api/triage/shop.test", body={"status": "Delete", "notes": "private note"})
        self.request("PUT", "/api/triage/old.test", body={"status": "Keep"})

    def drafts(self, query=""):
        status, _, data = self.request("GET", "/api/drafts" + query)
        self.assertEqual(status, 200)
        return json.loads(data)["drafts"]

    def test_only_delete_companies_get_a_draft(self):
        self.assertEqual([d["domain"] for d in self.drafts()], ["shop.test"])
        self.request("PUT", "/api/triage/old.test", body={"status": "Access request"})
        self.assertEqual(len(self.drafts()), 1)

    def test_draft_has_letter_and_no_link_until_an_address_is_saved(self):
        draft = self.drafts()[0]
        self.assertEqual(draft["subject"], "Request for erasure of personal data under GDPR Article 17")
        self.assertIn("Dear Shop data protection team,", draft["body"])
        self.assertEqual(draft["gmail_url"], "")
        self.assertIn("Add the company's privacy address", draft["warnings"][0])

    def test_saved_address_gives_gmail_link_with_letter(self):
        self.request("PUT", "/api/triage/shop.test", body={"send_to": "privacy@shop.test"})
        draft = self.drafts()[0]
        self.assertTrue(draft["gmail_url"].startswith("https://mail.google.com/mail/?"))
        self.assertIn("to=privacy%40shop.test", draft["gmail_url"])
        self.assertEqual(draft["warnings"], [])

    def test_own_address_in_send_to_gives_no_link(self):
        self.request("PUT", "/api/triage/shop.test", body={"send_to": "me@you.test"})
        draft = self.drafts("?email=me%40you.test")[0]
        self.assertEqual(draft["gmail_url"], "")
        self.assertIn("This is your own address", draft["warnings"][0])

    def test_name_replaces_placeholder_in_letter(self):
        self.request("PUT", "/api/triage/shop.test", body={"send_to": "privacy@shop.test"})
        draft = self.drafts("?name=Jane%20Doe")[0]
        self.assertIn("Jane Doe", draft["body"])
        self.assertNotIn("[Your full name]", draft["body"])

    def test_notes_are_not_in_the_draft(self):
        self.request("PUT", "/api/triage/shop.test", body={"send_to": "privacy@shop.test"})
        self.assertNotIn("private note", json.dumps(self.drafts()))

    def test_unrelated_address_is_flagged(self):
        self.request("PUT", "/api/triage/shop.test", body={"send_to": "privacy@unrelated.test"})
        draft = self.drafts()[0]
        self.assertIn("not at shop.test", draft["warnings"][0])

    def test_invalid_address_is_refused_and_not_kept(self):
        status, _, _ = self.request("PUT", "/api/triage/shop.test", body={"send_to": "not an address"})
        self.assertEqual(status, 400)
        self.assertEqual(self.drafts()[0]["to"], "")

    def test_name_too_long_is_400(self):
        status, _, _ = self.request("GET", "/api/drafts?name=" + "x" * 101)
        self.assertEqual(status, 400)

    def test_letter_never_uses_the_address_from_the_mail(self):
        # The synthetic mail is addressed to me@example.test; the letter must not name it.
        draft = self.drafts()[0]
        self.assertNotIn("me@example.test", draft["body"])
        self.assertIn("My email address: [your email address]", draft["body"])

    def test_typed_email_is_named_in_the_letter(self):
        status, _, data = self.request("GET", "/api/drafts?email=jane%40mine.test")
        self.assertEqual(status, 200)
        body = json.loads(data)["drafts"][0]["body"]
        self.assertIn("  - jane@mine.test", body)
        self.assertNotIn("me@example.test", body)

    def test_unsent_draft_has_no_request_date(self):
        draft = self.drafts()[0]
        self.assertEqual((draft["request_sent"], draft["deadline"], draft["sent_check"]), ("", "", ""))

    def test_marked_sent_draft_has_date_deadline_and_check(self):
        self.request("PUT", "/api/triage/shop.test",
                     body={"send_to": "privacy@shop.test", "request_sent": "2026-12-12"})
        draft = self.drafts()[0]
        self.assertEqual(draft["request_sent"], "2026-12-12")
        self.assertEqual(draft["deadline"], "2027-01-12")
        # The sample export has no Sent mail, so the check says it cannot tell yet.
        self.assertIn("cannot be checked", draft["sent_check"])
        self.request("PUT", "/api/triage/shop.test", body={"request_sent": ""})
        self.assertEqual(self.drafts()[0]["request_sent"], "")

    def test_newer_export_with_sent_mail_confirms_the_request(self):
        self.request("PUT", "/api/triage/shop.test",
                     body={"send_to": "privacy@shop.test", "request_sent": "2024-07-01"})
        self.upload(mbox(
            message(standard(sender="Shop <orders@shop.test>", labels="Inbox")),
            message(standard(sender="Me <me@example.test>", subject="Erasure request", to="privacy@shop.test",
                             date="Tue, 02 Jul 2024 10:00:00 +0000", labels="Sent")),
        ))
        self.assertEqual(self.drafts()[0]["sent_check"], "Sent to privacy@shop.test on 2024-07-02.")

    def test_invalid_typed_email_is_400(self):
        status, _, _ = self.request("GET", "/api/drafts?email=not-an-address")
        self.assertEqual(status, 400)


class SubjectOptInTests(ServerTestCase):
    keep_subjects = True

    def test_subjects_included_when_opted_in(self):
        self.upload(self.sample_mbox())
        _, _, data = self.request("GET", "/api/companies")
        shop = [c for c in json.loads(data)["companies"] if c["domain"] == "shop.test"][0]
        self.assertIn("Your receipt", shop["example_subjects"])


class BindTests(unittest.TestCase):
    def test_loopback_allowed(self):
        check_bind("127.0.0.1")
        check_bind("localhost")
        check_bind("::1")

    def test_public_address_refused(self):
        with self.assertRaises(ValueError):
            check_bind("192.168.1.10")

    def test_all_interfaces_only_inside_container(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError):
                check_bind("0.0.0.0")
        with mock.patch.dict(os.environ, {"FORGETME_IN_CONTAINER": "1"}):
            check_bind("0.0.0.0")


class TriageStoreProbe:
    """Read the saved file the way a restarted app would."""

    def __init__(self, data_dir):
        from forgetme.triage import TriageStore
        self.store = TriageStore(Path(data_dir) / "triage.json")

    def get(self, key):
        return self.store.get(key)


class ExportTests(ServerTestCase):
    def test_export_csv_has_no_ai_columns(self):
        self.upload(self.sample_mbox())
        status, headers, data = self.request("GET", "/api/export?delimiter=semicolon")
        self.assertEqual(status, 200)
        self.assertIn('filename="companies.csv"', headers["Content-Disposition"])
        self.assertNotIn(b"privacy_email", data)

    def test_export_for_ai_has_blank_fill_in_columns(self):
        self.upload(self.sample_mbox())
        self.request("PUT", "/api/triage/shop.test", body={"status": "Delete"})
        status, headers, data = self.request("GET", "/api/export-ai?delimiter=comma")
        self.assertEqual(status, 200)
        self.assertIn('filename="privacy-email-search.csv"', headers["Content-Disposition"])
        lines = data.decode("utf-8-sig").splitlines()
        self.assertEqual(lines[0], "domain,sender_name,status,emails,privacy_email,source_url,confidence")
        self.assertTrue(lines[1].startswith("shop.test,"))
        self.assertTrue(lines[1].endswith(",,,"))
        self.assertNotIn(b"orders@shop.test", data)

    def test_export_for_ai_lists_only_companies_decided_delete(self):
        self.upload(self.sample_mbox())
        self.request("PUT", "/api/triage/shop.test", body={"status": "Delete"})
        self.request("PUT", "/api/triage/old.test", body={"status": "Keep"})
        _, _, data = self.request("GET", "/api/export-ai?delimiter=comma")
        lines = data.decode("utf-8-sig").splitlines()
        self.assertEqual(len(lines), 2)  # header plus shop.test only
        self.assertTrue(lines[1].startswith("shop.test,"))
        self.assertNotIn("old.test", "\n".join(lines))

    def test_export_for_ai_with_no_drafted_companies_is_header_only(self):
        self.upload(self.sample_mbox())
        _, _, data = self.request("GET", "/api/export-ai?delimiter=comma")
        self.assertEqual(len(data.decode("utf-8-sig").splitlines()), 1)

    def test_export_for_ai_follows_the_delimiter(self):
        self.upload(self.sample_mbox())
        self.request("PUT", "/api/triage/shop.test", body={"status": "Delete"})
        _, _, data = self.request("GET", "/api/export-ai?delimiter=semicolon")
        self.assertEqual(data.decode("utf-8-sig").splitlines()[0],
                         "domain;sender_name;status;emails;privacy_email;source_url;confidence")

    def test_bad_delimiter_is_refused_for_both_exports(self):
        for path in ("/api/export?delimiter=tab", "/api/export-ai?delimiter=tab"):
            status, _, _ = self.request("GET", path)
            self.assertEqual(status, 400, path)


class ImportAiTests(ServerTestCase):
    """Round trip: Export for AI, the AI fills in privacy_email, Import, then save."""

    def setUp(self):
        super().setUp()
        self.upload(self.sample_mbox())
        self.request("PUT", "/api/triage/shop.test", body={"status": "Delete", "notes": "private note"})
        self.request("PUT", "/api/triage/old.test", body={"status": "Keep"})

    def filled_export(self, address, delimiter="semicolon"):
        _, _, data = self.request("GET", f"/api/export-ai?delimiter={delimiter}")
        sep = ";" if delimiter == "semicolon" else ","
        lines = data.decode("utf-8-sig").splitlines()
        lines[1] = lines[1][:-2] + sep.join([address, "https://shop.test/privacy", "high"])
        return ("﻿" + "\r\n".join(lines) + "\r\n").encode("utf-8")

    def preview(self, data):
        status, _, body = self.request("POST", "/api/import-ai", body=data,
                                       headers={"Content-Type": "text/csv"})
        return status, json.loads(body)

    def send_to(self):
        _, _, data = self.request("GET", "/api/companies")
        return {c["domain"]: c["send_to"] for c in json.loads(data)["companies"]}

    def test_preview_offers_the_address_and_saves_nothing(self):
        for delimiter in ("comma", "semicolon"):
            with self.subTest(delimiter=delimiter):
                status, out = self.preview(self.filled_export("privacy@shop.test", delimiter))
                self.assertEqual(status, 200)
                self.assertEqual([(r["key"], r["address"], r["action"]) for r in out["rows"]],
                                 [("shop.test", "privacy@shop.test", "add")])
                self.assertEqual(self.send_to()["shop.test"], "")

    def test_saving_the_ticked_addresses_fills_send_to(self):
        status, _, data = self.request("PUT", "/api/send-to",
                                       body={"addresses": {"shop.test": "privacy@shop.test"},
                                             "expected": {"shop.test": ""}})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data), {"updated": 1})
        self.assertEqual(self.send_to()["shop.test"], "privacy@shop.test")
        _, _, data = self.request("GET", "/api/drafts")
        self.assertIn("to=privacy%40shop.test", json.loads(data)["drafts"][0]["gmail_url"])
        self.assertEqual(TriageStoreProbe(self.data_dir).get("shop.test")["notes"], "private note")

    def test_saved_address_shows_as_replace(self):
        self.request("PUT", "/api/triage/shop.test", body={"send_to": "old@shop.test"})
        _, out = self.preview(self.filled_export("dpo@shop.test"))
        self.assertEqual(out["rows"][0]["action"], "replace")
        self.assertEqual(out["rows"][0]["current"], "old@shop.test")

    def test_company_not_decided_delete_is_skipped(self):
        data = ("domain,sender_name,status,emails,privacy_email,source_url,confidence\n"
                "old.test,Old,Delete,1,privacy@old.test,,\n").encode("utf-8")
        _, out = self.preview(data)
        self.assertEqual(out["rows"], [])
        self.assertEqual(out["skipped"][0]["domain"], "old.test")

    def test_wrong_columns_are_400(self):
        status, out = self.preview(b"domain,address\nshop.test,privacy@shop.test\n")
        self.assertEqual(status, 400)
        self.assertIn("columns", out["error"])

    def test_too_large_is_413(self):
        from forgetme.imports import MAX_IMPORT_BYTES
        status, _, _ = self.request("POST", "/api/import-ai", body=b"",
                                    headers={"Content-Length": str(MAX_IMPORT_BYTES + 1)})
        self.assertEqual(status, 413)

    def test_import_needs_the_token(self):
        status, _, _ = self.request("POST", "/api/import-ai", body=self.filled_export("p@shop.test"),
                                    token=False)
        self.assertEqual(status, 401)
        status, _, _ = self.request("PUT", "/api/send-to", body={"addresses": {"shop.test": "p@shop.test"},
                                                                  "expected": {"shop.test": ""}},
                                    token=False)
        self.assertEqual(status, 401)
        self.assertEqual(self.send_to()["shop.test"], "")

    def test_bad_save_bodies_change_nothing(self):
        none = {"shop.test": ""}
        for body in ({"addresses": {"shop.test": "privacy@shop.test", "gone.test": "p@gone.test"},
                      "expected": {"shop.test": "", "gone.test": ""}},
                     {"addresses": {"shop.test": "p@shop.test", "old.test": "p@old.test"},  # old is Keep
                      "expected": {"shop.test": "", "old.test": ""}},
                     {"addresses": {"shop.test": "not an address"}, "expected": none},
                     {"addresses": {}, "expected": {}},
                     {"addresses": ["shop.test"], "expected": none},
                     {"addresses": {"shop.test": "p@shop.test"}},
                     {"addresses": {"shop.test": "p@shop.test"}, "expected": {}},
                     {"addresses": {"shop.test": "p@shop.test"}, "expected": none, "extra": 1}):
            with self.subTest(body=body):
                status, _, _ = self.request("PUT", "/api/send-to", body=body)
                self.assertEqual(status, 400)
                self.assertEqual(self.send_to()["shop.test"], "")


    def test_address_typed_after_the_preview_is_not_replaced(self):
        _, out = self.preview(self.filled_export("ai@shop.test"))
        row = out["rows"][0]
        self.request("PUT", "/api/triage/shop.test", body={"send_to": "typed@shop.test"})
        status, _, data = self.request("PUT", "/api/send-to",
                                       body={"addresses": {row["key"]: row["address"]},
                                             "expected": {row["key"]: row["current"]}})
        self.assertEqual(status, 400)
        self.assertIn("Import the file again", json.loads(data)["error"])
        self.assertEqual(self.send_to()["shop.test"], "typed@shop.test")

    def test_more_than_the_status_bulk_limit_can_be_saved_at_once(self):
        from forgetme.triage import MAX_BULK_KEYS
        n = MAX_BULK_KEYS + 100
        self.upload(mbox(*[message(standard(sender=f"S{i} <hi@s{i}.test>", labels="Inbox"))
                           for i in range(n)]))
        keys = [f"s{i}.test" for i in range(n)]
        self.request("PUT", "/api/triage", body={"keys": keys[:MAX_BULK_KEYS], "status": "Delete"})
        self.request("PUT", "/api/triage", body={"keys": keys[MAX_BULK_KEYS:], "status": "Delete"})
        status, _, data = self.request("PUT", "/api/send-to",
                                       body={"addresses": {k: f"privacy@{k}" for k in keys},
                                             "expected": {k: "" for k in keys}})
        self.assertEqual(status, 200, data)
        self.assertEqual(json.loads(data), {"updated": n})


if __name__ == "__main__":
    unittest.main()
