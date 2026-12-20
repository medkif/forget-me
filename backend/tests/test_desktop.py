"""
Desktop app tests: the server's desktop mode (Quit, heartbeat, idle), the desktop
entry point's helpers, and whole runs of the entry point in a separate process
(it installs the network guard, which cannot be removed). Temporary folders only.
"""

import http.client
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from forgetme import __version__, desktop
from forgetme.server import HEARTBEAT_SECONDS, TOKEN_HEADER, make_server

BACKEND = Path(__file__).resolve().parents[1]
TOKEN = "desktop-test-token-0123456789"


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def call(port, method, path, token=TOKEN, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {TOKEN_HEADER: token} if token else {}
    conn.request(method, path, body=body, headers=headers)
    resp = conn.getresponse()
    data = resp.read()
    conn.close()
    return resp.status, data


class ServerModeTest(unittest.TestCase):
    def start(self, desktop_mode):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.clock = FakeClock()
        server = make_server("127.0.0.1", 0, tmp.name, token=TOKEN, desktop=desktop_mode, clock=self.clock)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()

        def stop():
            server.shutdown()
            server.server_close()
            thread.join(5)
        self.addCleanup(stop)
        return server, thread

    def test_app_info(self):
        for mode in (False, True):
            with self.subTest(desktop=mode):
                server, _ = self.start(mode)
                status, data = call(server.server_address[1], "GET", "/api/app")
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(data), {"desktop": mode, "version": __version__,
                                                    "heartbeat_seconds": HEARTBEAT_SECONDS})

    def test_quit_does_not_exist_outside_the_desktop_app(self):
        server, thread = self.start(False)
        status, _ = call(server.server_address[1], "POST", "/api/quit")
        self.assertEqual(status, 404)
        self.assertTrue(thread.is_alive())

    def test_quit_needs_the_token(self):
        server, thread = self.start(True)
        port = server.server_address[1]
        self.assertEqual(call(port, "POST", "/api/quit", token=None)[0], 401)
        self.assertEqual(call(port, "POST", "/api/quit", token="wrong-token-0123456789")[0], 401)
        self.assertEqual(call(port, "GET", "/api/progress")[0], 200)
        self.assertTrue(thread.is_alive())

    def test_quit_stops_the_server(self):
        server, thread = self.start(True)
        status, data = call(server.server_address[1], "POST", "/api/quit")
        self.assertEqual((status, json.loads(data)), (200, {"stopping": True}))
        thread.join(5)
        self.assertFalse(thread.is_alive())

    def test_quit_waits_for_a_running_analysis(self):
        server, thread = self.start(True)
        server.state.set_progress(state="running")
        status, _ = call(server.server_address[1], "POST", "/api/quit")
        self.assertEqual(status, 409)
        self.assertTrue(thread.is_alive())

    def test_only_requests_with_the_token_count_as_the_page(self):
        server, _ = self.start(True)
        port = server.server_address[1]
        self.clock.now += 600
        call(port, "GET", "/api/progress", token=None)      # 401: another program, not the page
        call(port, "GET", "/")                               # the page file itself carries no token
        self.assertEqual(server.state.idle_seconds(), 600)
        call(port, "GET", "/api/progress")
        self.assertEqual(server.state.idle_seconds(), 0)

    def test_never_idle_while_a_file_is_analysed(self):
        server, _ = self.start(True)
        server.state.set_progress(state="running")
        self.clock.now += 10_000
        self.assertEqual(server.state.idle_seconds(), 0)
        server.state.set_progress(state="done")
        self.assertEqual(server.state.idle_seconds(), 10_000)


class DataFolderTest(unittest.TestCase):
    def test_mac(self):
        self.assertEqual(desktop.default_data_dir("darwin", {}, "/Users/test"),
                         Path("/Users/test/Library/Application Support/Forget Me"))

    def test_windows_uses_local_not_roaming(self):
        env = {"LOCALAPPDATA": r"C:\Users\test\AppData\Local", "APPDATA": r"C:\Users\test\AppData\Roaming"}
        self.assertEqual(desktop.default_data_dir("win32", env, r"C:\Users\test"),
                         Path(r"C:\Users\test\AppData\Local") / "Forget Me")
        self.assertEqual(desktop.default_data_dir("win32", {}, "/home/test"),
                         Path("/home/test/AppData/Local/Forget Me"))

    def test_other_systems(self):
        self.assertEqual(desktop.default_data_dir("linux", {"XDG_DATA_HOME": "/xdg"}, "/home/test"),
                         Path("/xdg/Forget Me"))
        self.assertEqual(desktop.default_data_dir("linux", {}, "/home/test"),
                         Path("/home/test/.local/share/Forget Me"))

    def test_static_files_in_the_bundle(self):
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "_MEIPASS", "/bundle", create=True):
            self.assertEqual(desktop.static_dir(), Path("/bundle/frontend"))
        self.assertEqual(desktop.static_dir(), BACKEND.parent / "frontend")


class FilesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / "app"
        desktop.make_private_dir(self.dir)

    @unittest.skipIf(os.name == "nt", "Windows protects the folder with its own permissions")
    def test_folder_and_instance_file_are_private(self):
        self.assertEqual(stat.S_IMODE(self.dir.stat().st_mode), 0o700)
        desktop.write_private(self.dir / "instance.json", "{}")
        self.assertEqual(stat.S_IMODE((self.dir / "instance.json").stat().st_mode), 0o600)

    def test_one_copy_at_a_time(self):
        first = desktop.acquire_lock(self.dir)
        self.assertIsNotNone(first)
        self.assertIsNone(desktop.acquire_lock(self.dir))
        desktop.release_lock(first)
        again = desktop.acquire_lock(self.dir)
        self.assertIsNotNone(again)
        desktop.release_lock(again)

    def test_read_instance(self):
        path = self.dir / desktop.INSTANCE_FILE
        self.assertIsNone(desktop.read_instance(self.dir))
        desktop.write_private(path, json.dumps({"port": 54321, "token": TOKEN}))
        self.assertEqual(desktop.read_instance(self.dir), f"http://127.0.0.1:54321/?t={TOKEN}")
        for bad in ("not json", "[]", json.dumps({"port": 0, "token": TOKEN}),
                    json.dumps({"port": True, "token": TOKEN}), json.dumps({"port": "80", "token": TOKEN}),
                    json.dumps({"port": 54321, "token": "short"}),
                    json.dumps({"port": 54321, "token": TOKEN + "&x=1"})):
            with self.subTest(content=bad):
                path.write_text(bad, encoding="utf-8")
                self.assertIsNone(desktop.read_instance(self.dir))

    def test_wait_for_instance_gives_up(self):
        clock = FakeClock()
        def sleep(seconds):
            clock.now += seconds
        self.assertIsNone(desktop.wait_for_instance(self.dir, timeout=2, sleep=sleep, clock=clock))
        self.assertGreaterEqual(clock.now, 1002)

    def test_error_is_written_and_opened(self):
        opened = []
        with mock.patch.object(sys, "stderr", None):     # a windowed app has no console
            desktop.report_error(self.dir, "Something went wrong.", opened.append)
        text = (self.dir / desktop.ERROR_FILE).read_text(encoding="utf-8")
        self.assertIn("Something went wrong.", text)
        self.assertEqual(opened, [(self.dir / desktop.ERROR_FILE).resolve().as_uri()])


class DetachTest(unittest.TestCase):
    def test_only_the_packaged_mac_app_detaches(self):
        self.assertFalse(desktop.should_detach(False, "darwin"))          # from source
        with mock.patch.object(sys, "frozen", True, create=True):
            self.assertTrue(desktop.should_detach(False, "darwin"))
            self.assertFalse(desktop.should_detach(True, "darwin"))       # the background copy itself
            self.assertFalse(desktop.should_detach(False, "win32"))

    def test_background_copy_gets_the_same_options(self):
        with mock.patch.object(desktop.subprocess, "Popen") as popen:
            self.assertEqual(desktop.detach(["--data-dir", "/d", "-psn_0_12345"]), 0)
        args, kwargs = popen.call_args
        self.assertEqual(args[0], [sys.executable, "--data-dir", "/d", "--serve"])
        self.assertTrue(kwargs["start_new_session"])
        self.assertEqual(kwargs["stdout"], subprocess.DEVNULL)

    def test_detaching_main_opens_nothing_itself(self):
        with mock.patch.object(desktop, "should_detach", return_value=True), \
                mock.patch.object(desktop, "detach", return_value=0) as detach, \
                mock.patch.object(desktop.netguard, "install"), \
                mock.patch.object(desktop, "acquire_lock") as lock:
            self.assertEqual(desktop.main(["--no-browser"]), 0)
        detach.assert_called_once_with(["--no-browser"])
        lock.assert_not_called()


class IdleWatchTest(unittest.TestCase):
    def test_stops_the_server_once_idle(self):
        state = mock.Mock(idle_seconds=mock.Mock(side_effect=[5, 50, 99]))
        server = mock.Mock(state=state)
        stop = desktop.watch_idle(server, limit=50, every=0.01)
        for _ in range(200):
            if server.shutdown.called:
                break
            time.sleep(0.01)
        stop.set()
        server.shutdown.assert_called_once()
        self.assertEqual(state.idle_seconds.call_count, 2)


def desktop_process(*args, env=None):
    code = (f"import sys; sys.path.insert(0, {str(BACKEND)!r}); "
            "from forgetme.desktop import main; sys.exit(main(sys.argv[1:]))")
    return subprocess.Popen([sys.executable, "-I", "-c", code, *args], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)


class EntryPointTest(unittest.TestCase):
    """The entry point as the app runs it, in its own process."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = self.root / "data"

    def start(self, *extra, stale_token=None):
        proc = desktop_process("--data-dir", str(self.data), "--no-browser", *extra)

        def stop():
            if proc.poll() is None:
                proc.kill()
            proc.communicate()
        self.addCleanup(stop)
        for _ in range(200):
            info = self.instance()
            if info and info.get("token") != stale_token:
                return proc, info["port"], info["token"]
            if proc.poll() is not None:
                break
            time.sleep(0.05)
        if proc.poll() is None:
            proc.kill()                 # stop it first: reading its output waits for it to exit
        self.fail(f"the app did not start: {proc.communicate()[1].decode()}")

    def instance(self):
        try:
            return json.loads((self.data / desktop.INSTANCE_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def test_runs_until_quit(self):
        proc, port, token = self.start()
        status, data = call(port, "GET", "/api/app", token=token)
        self.assertEqual(json.loads(data)["desktop"], True)
        self.assertEqual(call(port, "GET", "/", token=None)[0], 200)   # the real UI files are found

        # A second copy finds the first one, opens its link and exits; the first keeps running.
        second = desktop_process("--data-dir", str(self.data), "--no-browser")
        self.assertEqual(second.wait(20), 0)
        second.communicate()
        self.assertIsNone(proc.poll())

        self.assertEqual(call(port, "POST", "/api/quit", token=token)[0], 200)
        self.assertEqual(proc.wait(10), 0)
        out, err = proc.communicate()
        self.assertEqual((out, err), (b"", b""))            # never prints
        self.assertIsNone(self.instance())                  # cleaned up
        self.assertTrue((self.data / "instance.lock").exists())

    def test_stops_by_itself_when_the_page_is_gone(self):
        proc, _, _ = self.start("--idle-seconds", "0.5")
        self.assertEqual(proc.wait(15), 0)
        self.assertIsNone(self.instance())

    def test_a_stale_instance_file_is_replaced(self):
        desktop.make_private_dir(self.data)
        (self.data / desktop.INSTANCE_FILE).write_text(json.dumps({"port": 1, "token": TOKEN}), encoding="utf-8")
        proc, port, token = self.start(stale_token=TOKEN)
        self.assertEqual(call(port, "POST", "/api/quit", token=token)[0], 200)
        self.assertEqual(proc.wait(10), 0)

    def test_self_check(self):
        proc = desktop_process("--self-check")
        self.assertEqual(proc.wait(30), 0)
        proc.communicate()

    def test_unusable_data_folder_is_reported(self):
        self.data.write_text("a file, not a folder", encoding="utf-8")
        temp = self.root / "temp"
        temp.mkdir()
        env = dict(os.environ, TMPDIR=str(temp), TEMP=str(temp), TMP=str(temp))
        proc = desktop_process("--data-dir", str(self.data), "--no-browser", env=env)
        self.assertEqual(proc.wait(30), 1)
        _, err = proc.communicate()
        report = (temp / desktop.ERROR_FILE).read_text(encoding="utf-8")
        self.assertIn("cannot use its data folder", report)
        self.assertIn(b"cannot use its data folder", err)


if __name__ == "__main__":
    unittest.main()
