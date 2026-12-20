"""
Network guard tests.

The guard is an audit hook, and an audit hook cannot be removed, so every test
that installs it runs in a separate Python process. The in-process tests call
the check function directly without installing it.

Every outside address here is reserved for documentation or testing
(192.0.2.0/24, 2001:db8::/32, the .test domain), so even a broken guard sends
nothing to a real host.
"""

import json
import socket
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

from forgetme import netguard

BACKEND = Path(__file__).resolve().parents[1]
OUTSIDE_V4 = "192.0.2.1"
OUTSIDE_V6 = "2001:db8::1"
OUTSIDE_NAME = "forget-me.test"

PRELUDE = f"""
import sys
sys.path[:0] = [{str(BACKEND)!r}, {str(BACKEND / "tests")!r}]
from forgetme import netguard

def attempt(fn):
    try:
        fn()
    except PermissionError as err:
        print("BLOCKED" if "network guard" in str(err) else "OTHER " + str(err))
        return
    except Exception as err:
        print("OTHER " + type(err).__name__)
        return
    print("ALLOWED")
"""


def run_python(code, timeout=60):
    """Run code in a fresh, isolated Python (no user site, no environment paths); return stdout."""
    script = PRELUDE + textwrap.dedent(code)
    proc = subprocess.run([sys.executable, "-I", "-c", script], capture_output=True,
                          text=True, timeout=timeout)
    if proc.returncode != 0:
        raise AssertionError(f"subprocess failed ({proc.returncode}):\n{proc.stderr}")
    return proc.stdout


def run_guarded(code, timeout=60):
    return run_python("netguard.install()\n" + textwrap.dedent(code), timeout)


class LoopbackNamesTest(unittest.TestCase):
    def test_loopback(self):
        for host in ("localhost", "LOCALHOST", "localhost.", "127.0.0.1", "127.1.2.3", "::1",
                     "[::1]", "::ffff:127.0.0.1", b"127.0.0.1", bytearray(b"localhost")):
            with self.subTest(host=host):
                self.assertTrue(netguard.is_loopback_host(host))

    def test_not_loopback(self):
        for host in (OUTSIDE_V4, OUTSIDE_V6, OUTSIDE_NAME, "0.0.0.0", "::", "", "::ffff:192.0.2.1",
                     "localhost.test", "127.0.0.1.test", "fe80::1%lo0", None, 2130706433, ("127.0.0.1",)):
            with self.subTest(host=host):
                self.assertFalse(netguard.is_loopback_host(host))


class CheckTest(unittest.TestCase):
    """The hook's decision for each event, called directly (not installed)."""

    def setUp(self):
        self.before = netguard.blocked_attempts

    def sock(self, family, kind=socket.SOCK_STREAM):
        s = socket.socket(family, kind)
        self.addCleanup(s.close)
        return s

    def assert_blocked(self, event, args):
        with self.assertRaisesRegex(PermissionError, "network guard"):
            netguard.check(event, args)

    def test_connect_and_send(self):
        v4 = self.sock(socket.AF_INET)
        udp = self.sock(socket.AF_INET, socket.SOCK_DGRAM)
        for event, sock in (("socket.connect", v4), ("socket.sendto", udp), ("socket.sendmsg", udp)):
            with self.subTest(event=event):
                netguard.check(event, (sock, ("127.0.0.1", 9)))
                netguard.check(event, (sock, ("localhost", 9)))
                self.assert_blocked(event, (sock, (OUTSIDE_V4, 9)))
                self.assert_blocked(event, (sock, (OUTSIDE_NAME, 9)))
                self.assert_blocked(event, (sock, ("0.0.0.0", 9)))

    @unittest.skipUnless(socket.has_ipv6, "no IPv6 support")
    def test_connect_ipv6(self):
        try:
            v6 = self.sock(socket.AF_INET6)
        except OSError:
            self.skipTest("cannot create an IPv6 socket")
        netguard.check("socket.connect", (v6, ("::1", 9, 0, 0)))
        self.assert_blocked("socket.connect", (v6, (OUTSIDE_V6, 9, 0, 0)))

    def test_sendmsg_on_connected_socket(self):
        # No address: the socket is connected, and that connect was checked.
        netguard.check("socket.sendmsg", (self.sock(socket.AF_INET, socket.SOCK_DGRAM), None))

    @unittest.skipUnless(hasattr(socket, "AF_UNIX"), "no Unix sockets")
    def test_unix_socket_is_local(self):
        netguard.check("socket.connect", (self.sock(socket.AF_UNIX), "/tmp/forget-me-test.sock"))

    def test_lookups(self):
        for event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"):
            with self.subTest(event=event):
                netguard.check(event, ("localhost", 80, 0, 0, 0))
                netguard.check(event, ("127.0.0.1", 80, 0, 0, 0))
                self.assert_blocked(event, (OUTSIDE_NAME, 80, 0, 0, 0))
                self.assert_blocked(event, (OUTSIDE_V4, 80, 0, 0, 0))
        netguard.check("socket.getaddrinfo", (None, 80, 0, 0, 0))
        self.assert_blocked("socket.gethostbyname", (None,))

    def test_getnameinfo(self):
        netguard.check("socket.getnameinfo", (("127.0.0.1", 80), 0))
        self.assert_blocked("socket.getnameinfo", ((OUTSIDE_V4, 80), 0))

    def test_other_events_pass(self):
        netguard.check("open", ("triage.json", "r", 0))
        netguard.check("socket.bind", (None, ("0.0.0.0", 0)))
        self.assertEqual(netguard.blocked_attempts, self.before)

    def test_refusals_are_counted(self):
        self.assert_blocked("socket.gethostbyname", (OUTSIDE_NAME,))
        self.assertEqual(netguard.blocked_attempts, self.before + 1)


class InstalledGuardTest(unittest.TestCase):
    """Real calls in a process with the guard installed."""

    def assert_all_blocked(self, code):
        lines = run_guarded(code).split()
        self.assertTrue(lines)
        self.assertEqual(set(lines), {"BLOCKED"}, lines)

    def test_tcp_connect(self):
        self.assert_all_blocked(f"""
        import socket
        def connect(method):
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(2)
            try:
                getattr(s, method)(({OUTSIDE_V4!r}, 80))
            finally:
                s.close()
        attempt(lambda: connect("connect"))
        attempt(lambda: connect("connect_ex"))
        attempt(lambda: socket.create_connection(({OUTSIDE_V4!r}, 80), timeout=2))
        attempt(lambda: socket.create_connection(({OUTSIDE_NAME!r}, 80), timeout=2))
        """)

    def test_udp_send(self):
        self.assert_all_blocked(f"""
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        attempt(lambda: s.sendto(b"x", ({OUTSIDE_V4!r}, 9)))
        if hasattr(s, "sendmsg"):
            attempt(lambda: s.sendmsg([b"x"], [], 0, ({OUTSIDE_V4!r}, 9)))
        attempt(lambda: s.connect(({OUTSIDE_V4!r}, 9)))
        s.close()
        """)

    def test_name_lookups(self):
        self.assert_all_blocked(f"""
        import socket
        attempt(lambda: socket.getaddrinfo({OUTSIDE_NAME!r}, 80))
        attempt(lambda: socket.gethostbyname({OUTSIDE_NAME!r}))
        attempt(lambda: socket.gethostbyname_ex({OUTSIDE_NAME!r}))
        attempt(lambda: socket.gethostbyaddr({OUTSIDE_V4!r}))
        attempt(lambda: socket.getnameinfo(({OUTSIDE_V4!r}, 80), 0))
        """)

    def test_http_clients(self):
        out = run_guarded(f"""
        import http.client, urllib.error, urllib.request
        def via_http_client():
            conn = http.client.HTTPConnection({OUTSIDE_NAME!r}, 80, timeout=2)
            conn.request("GET", "/")
        attempt(via_http_client)
        try:
            urllib.request.urlopen("http://{OUTSIDE_NAME}/", timeout=2)
            print("ALLOWED")
        except urllib.error.URLError as err:
            # urlopen wraps the error; the cause must still be the guard.
            print("BLOCKED" if isinstance(err.reason, PermissionError) else "OTHER")
        print(netguard.blocked_attempts)
        """).split()
        self.assertEqual(out[:2], ["BLOCKED", "BLOCKED"])
        self.assertGreaterEqual(int(out[2]), 2)

    def test_loopback_still_works(self):
        out = run_guarded("""
        import socket, threading
        def serve(listener):
            conn, _ = listener.accept()
            conn.sendall(conn.recv(16))
            conn.close()
        def echo(family, host, connect_to):
            listener = socket.socket(family, socket.SOCK_STREAM)
            listener.bind((host, 0))
            listener.listen(1)
            port = listener.getsockname()[1]
            threading.Thread(target=serve, args=(listener,), daemon=True).start()
            client = socket.create_connection((connect_to, port), timeout=5)
            client.sendall(b"ping")
            reply = client.recv(16)
            client.close()
            listener.close()
            return reply.decode()
        print(echo(socket.AF_INET, "127.0.0.1", "127.0.0.1"))
        print(echo(socket.AF_INET, "127.0.0.1", "localhost"))
        try:
            print(echo(socket.AF_INET6, "::1", "::1"))
        except OSError:
            print("ping")   # no IPv6 loopback on this machine
        print(netguard.blocked_attempts)
        """)
        self.assertEqual(out.split(), ["ping", "ping", "ping", "0"])

    def test_server_name_lookup_does_not_stop_startup(self):
        # HTTPServer.server_bind calls socket.getfqdn(host). For 0.0.0.0 (the container)
        # that looks up the machine's own name; the guard may refuse it, and getfqdn
        # must still return a name instead of failing.
        out = run_guarded("""
        import socket
        print(bool(socket.getfqdn("0.0.0.0")))
        print(bool(socket.getfqdn("127.0.0.1")))
        """)
        self.assertEqual(out.split(), ["True", "True"])

    def test_server_start_makes_no_name_lookup(self):
        # The app's server must not ask for this computer's name at all (slow on some systems).
        out = run_guarded("""
        import socket, tempfile
        from forgetme.server import make_server
        def no_lookup(*args, **kwargs):
            raise AssertionError("getfqdn called")
        socket.getfqdn = no_lookup
        tmp = tempfile.TemporaryDirectory()
        server = make_server("127.0.0.1", 0, tmp.name)
        print(server.server_name, server.server_port == server.server_address[1])
        server.server_close()
        tmp.cleanup()
        print(netguard.blocked_attempts)
        """)
        self.assertEqual(out.split(), ["127.0.0.1", "True", "0"])

    def test_install_twice_adds_one_hook(self):
        out = run_guarded("""
        import socket
        netguard.install()
        attempt(lambda: socket.gethostbyname("forget-me.test"))
        print(netguard.blocked_attempts)
        """)
        self.assertEqual(out.split(), ["BLOCKED", "1"])

    def test_command_line_entry_installs_guard(self):
        # main() must install the guard before it builds the server. Stop it right there.
        out = run_python(f"""
        import socket
        from forgetme import __main__ as entry
        def stop(*args, **kwargs):
            raise ValueError("stopped by test")
        entry.make_server = stop
        try:
            entry.main(["--port", "0"])
        except SystemExit:
            pass
        attempt(lambda: socket.gethostbyname({OUTSIDE_NAME!r}))
        """)
        self.assertEqual(out.split(), ["BLOCKED"])


class EndToEndTest(unittest.TestCase):
    """A whole session against a real server, with the guard on: nothing may be refused."""

    def test_normal_use_is_never_blocked(self):
        out = run_guarded("""
        import http.client, json, tempfile, threading
        from datetime import date
        from urllib.parse import quote
        from forgetme.server import TOKEN_HEADER, make_server
        from synth import mbox, message, standard

        tmp = tempfile.TemporaryDirectory()
        server = make_server("127.0.0.1", 0, tmp.name, token="t", today=lambda: date(2026, 12, 12))
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

        def call(method, path, body=None, content_type="application/json"):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            headers = {TOKEN_HEADER: "t"}
            if body is not None:
                headers["Content-Type"] = content_type
            conn.request(method, path, body=body, headers=headers)
            resp = conn.getresponse()
            data = resp.read()
            conn.close()
            return resp.status, data

        statuses = []
        def step(method, path, body=None, content_type="application/json"):
            status, data = call(method, path, body, content_type)
            statuses.append(status)
            return data

        upload = mbox(
            message(standard(sender="Shop <orders@shop.test>", subject="Welcome",
                             date="Mon, 01 Jan 2024 10:00:00 +0000", labels="Inbox")),
            message(standard(sender="News <hello@news.example.com>", subject="Weekly",
                             date="Thu, 05 Jun 2025 10:00:00 +0000", labels="Inbox")),
        )
        step("GET", "/")
        step("POST", "/api/analyze", upload, "application/octet-stream")
        step("GET", "/api/progress")
        companies = json.loads(step("GET", "/api/companies"))["companies"]
        key = companies[0]["key"]
        step("PUT", "/api/triage/" + quote(key, safe=""),
             json.dumps({"status": "Delete", "send_to": "privacy@shop.test"}))
        step("PUT", "/api/triage", json.dumps({"keys": [companies[1]["key"]], "status": "Keep"}))
        step("GET", "/api/export")
        ai_csv = step("GET", "/api/export-ai")
        step("POST", "/api/import-ai", ai_csv, "text/csv")
        step("GET", "/api/drafts?name=Test%20Person&email=me%40example.test")
        server.shutdown()
        server.server_close()
        tmp.cleanup()
        print(json.dumps({"companies": len(companies), "statuses": statuses,
                          "blocked": netguard.blocked_attempts}))
        """)
        result = json.loads(out)
        self.assertEqual(result["companies"], 2)
        self.assertEqual(set(result["statuses"]), {200}, result["statuses"])
        self.assertEqual(result["blocked"], 0)


if __name__ == "__main__":
    unittest.main()
