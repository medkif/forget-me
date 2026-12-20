"""
Checks on the desktop app's build files. They read text only, and run the smoke
test against the source, so they need neither PyInstaller nor a build.
"""

import re
import subprocess
import sys
import unittest
from pathlib import Path

from forgetme import __version__

ROOT = Path(__file__).resolve().parents[2]
PACKAGING = ROOT / "packaging"
SPEC = (PACKAGING / "forget-me.spec").read_text(encoding="utf-8")
RELEASE = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")


class BuildFilesTest(unittest.TestCase):
    def test_version_is_plain(self):
        self.assertRegex(__version__, r"^\d+\.\d+\.\d+$")

    def test_build_tool_is_pinned_exactly(self):
        lines = [l.strip() for l in (PACKAGING / "build-requirements.txt").read_text(encoding="utf-8").splitlines()
                 if l.strip() and not l.lstrip().startswith("#")]
        self.assertTrue(lines)
        for line in lines:
            self.assertRegex(line, r"^[A-Za-z0-9_.-]+==\d[\w.]*$")

    def test_spec_bundles_the_ui_and_no_console(self):
        self.assertIn('datas=[(str(ROOT / "frontend"), "frontend")]', SPEC)
        self.assertIn('"forgetme.proxy"', SPEC)                 # Docker-only code stays out
        self.assertEqual(SPEC.count("console=False"), 2)
        self.assertIn('"LSUIElement": True', SPEC)
        self.assertIn('packaging" / "launch.py"', SPEC)

    def test_entry_script_runs_the_desktop_app(self):
        self.assertIn("from forgetme.desktop import main", (PACKAGING / "launch.py").read_text(encoding="utf-8"))

    def test_release_is_a_draft_built_from_tested_and_smoke_tested_code(self):
        self.assertIn("--draft --prerelease", RELEASE)
        steps = [RELEASE.index(s) for s in ("python -m unittest discover", "pip install --only-binary=:all: -r packaging/build-requirements.txt",
                                             "PyInstaller --noconfirm --clean packaging/forget-me.spec",
                                             "packaging/smoke_test.py", "upload-artifact")]
        self.assertEqual(steps, sorted(steps))
        self.assertIn("attest-build-provenance", RELEASE)
        self.assertIn("SHA256SUMS.txt", RELEASE)
        self.assertIn("--notes-file packaging/release-notes.md", RELEASE)
        # Only the release job may write; the build job reads.
        self.assertRegex(RELEASE, r"(?m)^permissions:\n  contents: read$")

    def test_release_notes_name_the_downloads(self):
        notes = (PACKAGING / "release-notes.md").read_text(encoding="utf-8")
        assets = re.findall(r"(?m)^\s+asset: (\S+)$", RELEASE)
        self.assertEqual(len(assets), 2)
        for asset in assets:
            self.assertIn(asset, notes)

    def test_builds_are_ignored(self):
        for name in (".gitignore", ".dockerignore"):
            text = (ROOT / name).read_text(encoding="utf-8")
            for pattern in ("build/", "dist/"):
                self.assertRegex(text, rf"(?m)^{re.escape(pattern)}$", f"{pattern} not in {name}")


class SmokeTestOnSourceTest(unittest.TestCase):
    def test_smoke_test_passes_on_the_source(self):
        proc = subprocess.run([sys.executable, str(PACKAGING / "smoke_test.py"),
                               sys.executable, "-m", "forgetme.desktop"],
                              cwd=str(ROOT / "backend"), capture_output=True, text=True, timeout=300)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("Smoke test passed.", proc.stdout)


if __name__ == "__main__":
    unittest.main()
