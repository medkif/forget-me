"""
Checks on the container files. These read the text only, so they run without Docker.
Live checks (docker inspect, docker diff, outbound request from the app) are in README.md.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
DOCKERFILE = (ROOT / "Dockerfile").read_text(encoding="utf-8")
DOCKERIGNORE = (ROOT / ".dockerignore").read_text(encoding="utf-8")
GITIGNORE = (ROOT / ".gitignore").read_text(encoding="utf-8")


def service_block(name):
    """The text of one service in the compose file (until the next top-level key)."""
    m = re.search(rf"^  {name}:\n(.*?)(?=^\S|^  \w+:\n)", COMPOSE, re.S | re.M)
    if not m:
        raise AssertionError(f"service {name} not found")
    return m.group(1)


def top_block(name):
    m = re.search(rf"^{name}:\n(.*?)(?=^\S|\Z)", COMPOSE, re.S | re.M)
    if not m:
        raise AssertionError(f"section {name} not found")
    return m.group(1)


class ComposeIsolationTests(unittest.TestCase):
    def test_app_has_no_published_ports(self):
        self.assertNotIn("ports:", service_block("app"))

    def test_app_is_only_on_internal_network(self):
        self.assertIn("networks: [internal]", service_block("app"))

    def test_internal_network_has_no_external_access(self):
        self.assertRegex(top_block("networks"), r"internal:\n\s+internal: true")

    def test_only_published_port_is_loopback(self):
        ports = re.findall(r'"([^"]+:\d+:\d+)"', COMPOSE)
        self.assertEqual(ports, ["127.0.0.1:8765:8080"])

    def test_no_host_bind_mounts(self):
        # Only the named volume for triage data may be mounted. No host path, so no mail.
        blocks = re.findall(r"^    volumes:\n((?:      - .*\n)+)", COMPOSE, re.M)
        volumes = []
        for block in blocks:
            for line in block.strip().splitlines():
                spec = line.strip()[len("- "):].split("#", 1)[0].strip()   # drop "- " and any comment
                volumes.append(tuple(spec.split(":", 1)))
        self.assertEqual(volumes, [("forget-me-data", "/data")])

    def test_containers_are_hardened(self):
        for name in ("app", "proxy"):
            block = service_block(name)
            self.assertIn("read_only: true", block, name)
            self.assertIn("cap_drop: [ALL]", block, name)
            self.assertIn("no-new-privileges:true", block, name)
            self.assertIn('user: "10001:10001"', block, name)

    def test_proxy_is_the_only_published_service(self):
        self.assertIn("ports:", service_block("proxy"))


class DockerfileTests(unittest.TestCase):
    def test_both_targets_run_as_non_root(self):
        self.assertEqual(DOCKERFILE.count("USER 10001:10001"), 2)

    def test_proxy_image_contains_only_the_proxy(self):
        proxy_part = DOCKERFILE.split("FROM base AS proxy", 1)[1]
        self.assertIn("COPY backend/forgetme/proxy.py", proxy_part)
        self.assertNotIn("COPY backend/forgetme ./", proxy_part)

    def test_app_is_told_it_is_in_a_container(self):
        self.assertIn("FORGETME_IN_CONTAINER=1", DOCKERFILE)


class IgnoreRulesTests(unittest.TestCase):
    def test_mail_and_personal_data_excluded_from_build(self):
        for pattern in ("*.mbox", "*.zip", "*.csv", "data/", "takeout*/"):
            self.assertIn(pattern, DOCKERIGNORE, pattern)

    def test_mail_and_personal_data_excluded_from_git(self):
        for pattern in ("*.mbox", "*.zip", "*.csv", "data/", "takeout*/", "triage*.json"):
            self.assertIn(pattern, GITIGNORE, pattern)


if __name__ == "__main__":
    unittest.main()
