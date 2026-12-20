"""
Smoke test for a built desktop app. Standard library only; release.yml runs it on
each build before anything is uploaded, and the test suite runs it on the source.

    python packaging/smoke_test.py PROGRAM [ARG...]

It checks that the network guard is active, that the app starts and serves its
page, that a second copy does not start a second server, and that Quit stops it.
"""

import http.client
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PAGE_FILES = ("app.js", "guide.js", "letters.js", "style.css")


class SmokeFailure(Exception):
    pass


def wait_for(check, seconds, what):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = check()
        if value:
            return value
        time.sleep(0.2)
    raise SmokeFailure(f"timed out waiting for {what}")


def read_instance(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def request(port, method, path, token=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
    conn.request(method, path, headers={"X-Forgetme-Token": token} if token else {})
    resp = conn.getresponse()
    body = resp.read()
    conn.close()
    return resp.status, body


def expect(condition, message):
    if not condition:
        raise SmokeFailure(message)


def smoke(command, startup_seconds=120):
    check = subprocess.run(command + ["--self-check"], timeout=startup_seconds)
    expect(check.returncode == 0, "the network guard did not refuse an outside lookup")

    tmp = Path(tempfile.mkdtemp(prefix="forget-me-smoke-"))
    data = tmp / "data"
    instance = data / "instance.json"
    args = ["--data-dir", str(data), "--no-browser"]
    proc = subprocess.Popen(command + args)
    try:
        info = wait_for(lambda: read_instance(instance), startup_seconds, "the app to start")
        port, token = info["port"], info["token"]

        status, body = request(port, "GET", "/")
        expect(status == 200 and b"Forget Me" in body, f"the page did not load ({status})")
        for name in PAGE_FILES:
            expect(request(port, "GET", "/" + name)[0] == 200, f"{name} is missing from the build")
        status, body = request(port, "GET", "/api/app", token)
        expect(status == 200 and json.loads(body)["desktop"] is True, "the app is not in desktop mode")
        expect(request(port, "GET", "/api/app")[0] == 401, "the API answered without the token")

        second = subprocess.run(command + args, timeout=startup_seconds)
        expect(second.returncode == 0, "a second copy failed")
        time.sleep(2)
        expect(read_instance(instance) == info, "a second copy started its own server")

        expect(request(port, "POST", "/api/quit", token)[0] == 200, "Quit was refused")
        wait_for(lambda: not instance.exists(), 60, "the app to stop")
        expect(proc.wait(60) == 0, f"the app exited with {proc.returncode}")
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    try:
        smoke(list(argv))
    except (SmokeFailure, subprocess.TimeoutExpired, OSError, KeyError, ValueError) as err:
        print(f"SMOKE TEST FAILED: {err}")
        return 1
    print("Smoke test passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
