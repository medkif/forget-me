"""
Desktop entry point: what opening the downloaded app runs. Standard library only.

Run from source with:  python3 -m forgetme.desktop

It does what a person does by hand with `python3 -m forgetme`, without a terminal:
  * installs the network guard first;
  * keeps triage data in a fixed folder for this computer account, since a
    double-clicked app does not start in a useful folder;
  * lets the system pick a free port and opens the browser on the link;
  * lets only one copy run: a second copy opens the first one's link and exits;
  * stops when the page's Quit button is pressed, or when the page has not been
    heard from for IDLE_EXIT_SECONDS (the tab was closed).

It never prints: a windowed app on Windows has no console, and print would fail.
Startup problems go to startup-error.txt in the data folder, which is then opened.

On macOS the packaged app hands over to a background copy of itself and exits at
once. macOS does not start an app that is already running; it only brings it to
the front, which a program without windows ignores. Because the app has exited,
opening it again starts it again, and that copy brings up the open tab.
"""

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from pathlib import Path

from . import netguard
from .server import STATIC_DIR, make_server

APP_FOLDER = "Forget Me"
INSTANCE_FILE = "instance.json"     # port and token of the running copy, for a second copy
LOCK_FILE = "instance.lock"         # held while a copy runs; the system frees it if the copy dies
ERROR_FILE = "startup-error.txt"
IDLE_EXIT_SECONDS = 30 * 60
IDLE_CHECK_SECONDS = 30
WAIT_FOR_FIRST_COPY_SECONDS = 15
TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{16,}$")


class StartupError(Exception):
    """A problem to explain to the user in plain words."""


def default_data_dir(platform=None, environ=None, home=None):
    """
    The folder for triage.json. It belongs to this computer account and is never synced:
    on Windows LOCALAPPDATA, not APPDATA, which a work network can copy to other machines.
    """
    platform = platform or sys.platform
    environ = os.environ if environ is None else environ
    home = Path(home) if home is not None else Path.home()
    if platform == "darwin":
        return home / "Library" / "Application Support" / APP_FOLDER
    if platform.startswith("win"):
        base = environ.get("LOCALAPPDATA")
        return (Path(base) if base else home / "AppData" / "Local") / APP_FOLDER
    base = environ.get("XDG_DATA_HOME")
    return (Path(base) if base else home / ".local" / "share") / APP_FOLDER


def static_dir():
    """The UI files: inside the bundle when packaged, else the repo's frontend folder."""
    bundle = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and bundle:
        return Path(bundle) / "frontend"
    return STATIC_DIR


def make_private_dir(path):
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name != "nt":
        os.chmod(path, 0o700)           # mkdir's mode is reduced by the umask


def write_private(path, text):
    """Write a file only this account can read, replacing it in one step."""
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    if os.name != "nt":
        os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def acquire_lock(data_dir):
    """Return an open lock file if no other copy runs, else None. Keep it open while running."""
    fh = open(data_dir / LOCK_FILE, "a+b")
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return None
    return fh


def release_lock(fh):
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass
    fh.close()


def app_url(port, token):
    return f"http://127.0.0.1:{port}/?t={token}"


def read_instance(data_dir):
    """The running copy's link, or None if the file is missing or not what we wrote."""
    try:
        info = json.loads((data_dir / INSTANCE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(info, dict):
        return None
    port, token = info.get("port"), info.get("token")
    if not isinstance(port, int) or isinstance(port, bool) or not 0 < port < 65536:
        return None
    if not isinstance(token, str) or not TOKEN_PATTERN.match(token):
        return None
    return app_url(port, token)


def wait_for_instance(data_dir, timeout=WAIT_FOR_FIRST_COPY_SECONDS, sleep=time.sleep,
                      clock=time.monotonic):
    """The first copy may still be starting: wait a little for its link."""
    end = clock() + timeout
    while True:
        url = read_instance(data_dir)
        if url or clock() >= end:
            return url
        sleep(0.1)


def watch_idle(server, limit, every=IDLE_CHECK_SECONDS):
    """Stop the server once the page has been silent for `limit` seconds. Returns a stop event."""
    stop = threading.Event()

    def run():
        while not stop.wait(every):
            if server.state.idle_seconds() >= limit:
                server.shutdown()
                return

    threading.Thread(target=run, daemon=True).start()
    return stop


def self_check():
    """For the release build's smoke test: 0 only if the network guard refuses an outside lookup."""
    try:
        socket.getaddrinfo("forget-me.test", 80)
    except PermissionError:
        return 0
    except OSError:
        return 1
    return 1


def should_detach(serve, platform=None):
    """Only the packaged macOS app hands over to a background copy (see the module notes)."""
    platform = platform or sys.platform
    return platform == "darwin" and bool(getattr(sys, "frozen", False)) and not serve


def detach(argv):
    """Start a background copy with the same options, which does the work, and return."""
    args = [a for a in argv if not a.startswith("-psn_")]    # old macOS added a process serial number
    subprocess.Popen([sys.executable, *args, "--serve"], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     close_fds=True, start_new_session=True)
    return 0


def run(data_dir, open_url, idle_limit):
    """Serve until Quit or idle. The caller holds the lock."""
    try:
        (data_dir / INSTANCE_FILE).unlink()     # left by a copy that did not exit cleanly
    except FileNotFoundError:
        pass
    server = make_server("127.0.0.1", 0, data_dir, static_dir=static_dir(), desktop=True)
    stop = None
    try:
        port = server.server_address[1]
        write_private(data_dir / INSTANCE_FILE, json.dumps({"port": port, "token": server.state.token}))
        stop = watch_idle(server, idle_limit, every=min(IDLE_CHECK_SECONDS, max(idle_limit / 4, 0.05)))
        open_url(app_url(port, server.state.token))
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass                                    # started from a terminal and stopped with Ctrl+C
    finally:
        if stop is not None:
            stop.set()
        server.server_close()
        try:
            (data_dir / INSTANCE_FILE).unlink()
        except FileNotFoundError:
            pass
    return 0


def report_error(data_dir, message, open_url):
    """Tell the user without a console: write the message to a file and open it."""
    text = ("Forget Me could not start.\n\n" + message + "\n\n"
            "Close this file and open Forget Me again. If it happens again, restart the computer.\n")
    if sys.stderr is not None:
        try:
            sys.stderr.write(text)
        except (OSError, ValueError):
            pass
    for folder in (data_dir, Path(tempfile.gettempdir())):
        try:
            path = folder / ERROR_FILE
            path.write_text(text, encoding="utf-8")
        except OSError:
            continue
        open_url(path.resolve().as_uri())
        return


def main(argv=None):
    # First, before anything can open a socket: only this computer may be contacted.
    netguard.install()
    ap = argparse.ArgumentParser(prog="forget-me-desktop",
                                 description="Open Forget Me in the browser, as the desktop app does.")
    ap.add_argument("--data-dir", default=None,
                    help="where triage.json is kept (default: this account's app data folder)")
    ap.add_argument("--no-browser", action="store_true", help="do not open the browser (for tests)")
    ap.add_argument("--self-check", action="store_true",
                    help="exit 0 if the network guard works, 1 if not (for the release build)")
    ap.add_argument("--idle-seconds", type=float, default=IDLE_EXIT_SECONDS, help=argparse.SUPPRESS)
    ap.add_argument("--serve", action="store_true", help=argparse.SUPPRESS)   # the macOS background copy
    argv = sys.argv[1:] if argv is None else list(argv)
    args, _ = ap.parse_known_args(argv)   # the system may add options of its own

    if args.self_check:
        return self_check()

    data_dir = Path(args.data_dir) if args.data_dir else default_data_dir()
    open_url = (lambda url: None) if args.no_browser else webbrowser.open
    try:
        if should_detach(args.serve):
            return detach(argv)
        try:
            make_private_dir(data_dir)
            lock = acquire_lock(data_dir)
        except OSError as err:
            raise StartupError(f"It cannot use its data folder, {data_dir}: {err.strerror or err}")
        if lock is None:
            url = wait_for_instance(data_dir)
            if url is None:
                raise StartupError("Forget Me seems to be open already, but it did not answer.")
            open_url(url)
            return 0
        try:
            return run(data_dir, open_url, args.idle_seconds)
        finally:
            release_lock(lock)
    except StartupError as err:
        report_error(data_dir, str(err), open_url)
    except OSError as err:
        report_error(data_dir, f"The system refused: {err.strerror or err}", open_url)
    return 1


if __name__ == "__main__":
    sys.exit(main())
