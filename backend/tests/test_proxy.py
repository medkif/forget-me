"""
The proxy in front of the real app, on loopback. Synthetic mail only.
Checks that uploads stream through, that the app still sees the browser's Host,
that an aborted upload is not used, and that no temp files are created.
"""

import http.client
import json
import socket
import tempfile
import threading
import time
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from forgetme.proxy import ProxyServer
from forgetme.server import TOKEN_HEADER, make_server
from synth import mbox, message, standard

PROXY_SOURCE = Path(__file__).resolve().parent.parent / "forgetme" / "proxy.py"


def sample_mbox(n=3):
    return mbox(*[message(standard(sender="Shop <orders@shop.test>", subject=f"Order {i}",
                                   date="Mon, 01 Jan 2024 10:00:00 +0000", labels="Inbox"))
                  for i in range(n)])


class ProxyTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        static = root / "static"
        static.mkdir()
        (static / "index.html").write_text("<!doctype html><p>proxied-ui</p>", encoding="utf-8")
        self.app = make_server("127.0.0.1", 0, root / "data", token="proxy-token",
                               static_dir=static, today=lambda: date(2026, 12, 12))
        self.app_port = self.app.server_address[1]
        self.proxy = ProxyServer(("127.0.0.1", 0), f"127.0.0.1:{self.app_port}", upstream_timeout=30)
        self.port = self.proxy.server_address[1]
        # Real Host the browser would use: the app must see this, so set it as the public port.
        self.app.state.allowed_hosts = {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}
        self.threads = [threading.Thread(target=s.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
                        for s in (self.app, self.proxy)]
        for t in self.threads:
            t.start()

    def tearDown(self):
        for s in (self.proxy, self.app):
            s.shutdown()
            s.server_close()
        self._tmp.cleanup()

    def request(self, method, path, body=None, headers=None, token=True):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        hdrs = dict(headers or {})
        if token and path.startswith("/api/"):
            hdrs.setdefault(TOKEN_HEADER, "proxy-token")
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        conn.putrequest(method, path, skip_host="Host" in hdrs, skip_accept_encoding=True)
        for k, v in hdrs.items():
            conn.putheader(k, v)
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


class ForwardingTests(ProxyTestCase):
    def test_page_is_served_through_proxy(self):
        status, headers, data = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"proxied-ui", data)
        self.assertIn("default-src 'self'", headers["Content-Security-Policy"])

    def test_upload_is_analysed_through_proxy(self):
        status, _, data = self.upload(sample_mbox(3))
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["state"], "done")
        _, _, view = self.request("GET", "/api/companies")
        self.assertEqual(json.loads(view)["summary"]["messages"], 3)

    def test_large_upload_streams_through(self):
        big = sample_mbox(0) + b"".join(
            message(standard(sender=f"Shop <o{i % 40}@shop{i % 40}.test>", subject=f"Order {i}",
                             date="Mon, 01 Jan 2024 10:00:00 +0000", labels="Inbox"),
                    body="filler line for size\n" * 500)
            for i in range(1500))
        self.assertGreater(len(big), 15 * 1024 * 1024)
        status, _, _ = self.upload(big)
        self.assertEqual(status, 200)
        _, _, view = self.request("GET", "/api/companies")
        self.assertEqual(json.loads(view)["summary"]["messages"], 1500)

    def test_upload_creates_no_temp_files(self):
        # The upload path must never reach a temp-file API, in the proxy or in the app.
        def refuse(*args, **kwargs):
            raise AssertionError("temp file created during upload")
        with mock.patch.object(tempfile, "mkstemp", refuse), \
             mock.patch.object(tempfile, "NamedTemporaryFile", refuse), \
             mock.patch.object(tempfile, "TemporaryFile", refuse), \
             mock.patch.object(tempfile, "SpooledTemporaryFile", refuse):
            status, _, _ = self.upload(sample_mbox(50))
        self.assertEqual(status, 200)

    def test_host_header_reaches_the_app(self):
        status, _, _ = self.request("GET", "/", headers={"Host": "evil.test"})
        self.assertEqual(status, 403)

    def test_csv_export_passes_through(self):
        self.upload(sample_mbox(3))
        status, headers, data = self.request("GET", "/api/export?delimiter=semicolon")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "text/csv; charset=utf-8")
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))

    def test_wrong_token_still_refused_through_proxy(self):
        status, _, _ = self.request("GET", "/api/companies", headers={TOKEN_HEADER: "wrong"}, token=False)
        self.assertEqual(status, 401)


class AbortedUploadTests(ProxyTestCase):
    def test_aborted_upload_is_not_used(self):
        self.upload(sample_mbox(3))
        data = sample_mbox(40)
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=10)
        sock.sendall((f"POST /api/analyze HTTP/1.0\r\nHost: 127.0.0.1:{self.port}\r\n"
                      f"{TOKEN_HEADER}: proxy-token\r\nContent-Length: {len(data)}\r\n\r\n").encode())
        sock.sendall(data[: len(data) // 2])
        sock.close()                     # browser goes away half way

        deadline = time.time() + 5
        progress = {}
        while time.time() < deadline:
            _, _, body = self.request("GET", "/api/progress")
            progress = json.loads(body)
            if progress["state"] == "error":
                break
            time.sleep(0.05)
        self.assertEqual(progress["state"], "error")
        _, _, view = self.request("GET", "/api/companies")
        self.assertEqual(json.loads(view)["summary"]["messages"], 3)   # previous results kept


class ErrorTests(ProxyTestCase):
    def test_chunked_upload_is_refused(self):
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=10)
        sock.sendall((f"POST /api/analyze HTTP/1.0\r\nHost: 127.0.0.1:{self.port}\r\n"
                      f"{TOKEN_HEADER}: proxy-token\r\nTransfer-Encoding: chunked\r\n\r\n").encode())
        reply = sock.recv(4096)
        sock.close()
        self.assertIn(b" 411 ", reply.split(b"\r\n", 1)[0])

    def test_unreachable_app_gives_502(self):
        dead = socket.socket()
        dead.bind(("127.0.0.1", 0))
        closed_port = dead.getsockname()[1]
        dead.close()
        proxy = ProxyServer(("127.0.0.1", 0), f"127.0.0.1:{closed_port}", upstream_timeout=5)
        t = threading.Thread(target=proxy.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        t.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", proxy.server_address[1], timeout=10)
            conn.request("GET", "/")
            self.assertEqual(conn.getresponse().status, 502)
            conn.close()
        finally:
            proxy.shutdown()
            proxy.server_close()


class ProxySourceTests(unittest.TestCase):
    def test_proxy_has_no_file_or_logging_code(self):
        source = PROXY_SOURCE.read_text(encoding="utf-8")
        for forbidden in ("import tempfile", "tempfile.", "open(", "import logging", "logging.", "shutil", "os.write"):
            self.assertNotIn(forbidden, source, forbidden)

    def test_proxy_is_standalone(self):
        source = PROXY_SOURCE.read_text(encoding="utf-8")
        self.assertNotIn("from .", source)
        self.assertNotIn("from forgetme", source)


if __name__ == "__main__":
    unittest.main()
