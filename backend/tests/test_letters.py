"""
The letter in backend/forgetme/letters.py must equal frontend/letters.js, because the
drafts tab and the details panel must say the same thing. Skipped when node is not installed.
Synthetic companies only.
"""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from forgetme.letters import letter_body, letter_subject

TODAY = "2026-12-13"
LETTERS_JS = Path(__file__).resolve().parents[2] / "frontend" / "letters.js"

CASES = [
    {"type": "erasure", "company": {"sender_name": "Shop Example", "domain": "shop.example.com",
     "sent_to_address": "me@example.test; alt@example.test"}},
    {"type": "access", "company": {"sender_name": "", "domain": "shop.example.com",
     "sent_to_address": ""}},
    {"type": "access", "company": {"sender_name": "  Müller GmbH  ", "domain": "x.example.com",
     "sent_to_address": "a@example.test"}},
    {"type": "erasure", "company": {"sender_name": "", "domain": "", "sent_to_address": ""}},
]

DRIVER = """import { readFileSync } from "node:fs";
import { letterSubject, letterBody } from "./letters.js";
const cases = JSON.parse(readFileSync("cases.json", "utf8"));
process.stdout.write(JSON.stringify(cases.map((c) => ({
  subject: letterSubject(c.type),
  body: letterBody(c.type, c.company, "%s"),
}))));
""" % TODAY


class LetterTests(unittest.TestCase):
    def test_subjects(self):
        self.assertEqual(letter_subject("access"), "Subject access request under GDPR Article 15")
        self.assertEqual(letter_subject("erasure"),
                         "Request for erasure of personal data under GDPR Article 17")

    def test_unknown_type_is_refused(self):
        with self.assertRaises(ValueError):
            letter_body("marketing", {}, TODAY)

    def test_matches_letters_js(self):
        node = shutil.which("node")
        if not node or not LETTERS_JS.exists():
            self.skipTest("node or frontend/letters.js not available")
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            shutil.copy(LETTERS_JS, folder / "letters.js")
            (folder / "package.json").write_text('{"type": "module"}', encoding="utf-8")
            (folder / "driver.mjs").write_text(DRIVER, encoding="utf-8")
            (folder / "cases.json").write_text(json.dumps(CASES), encoding="utf-8")
            result = subprocess.run([node, "driver.mjs"], cwd=tmp, capture_output=True,
                                    encoding="utf-8", timeout=60, check=True)
        for case, expected in zip(CASES, json.loads(result.stdout)):
            self.assertEqual(letter_subject(case["type"]), expected["subject"])
            self.assertEqual(letter_body(case["type"], case["company"], TODAY), expected["body"])


if __name__ == "__main__":
    unittest.main()
