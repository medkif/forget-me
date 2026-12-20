"""Triage store and deadlines. Uses a temporary folder; never touches real data."""

import json
import os
import stat
import tempfile
import unittest
from datetime import date
from pathlib import Path

from forgetme.triage import MAX_NOTES_LENGTH, TriageError, TriageStore, deadline_for


class DeadlineTests(unittest.TestCase):
    def test_ordinary_day(self):
        self.assertEqual(deadline_for(date(2025, 3, 15)), date(2025, 4, 15))

    def test_end_of_month_clamps_to_shorter_month(self):
        self.assertEqual(deadline_for(date(2025, 1, 31)), date(2025, 2, 28))

    def test_leap_year_february(self):
        self.assertEqual(deadline_for(date(2024, 1, 31)), date(2024, 2, 29))
        self.assertEqual(deadline_for(date(2024, 2, 29)), date(2024, 3, 29))

    def test_december_rolls_into_next_year(self):
        self.assertEqual(deadline_for(date(2025, 12, 15)), date(2026, 1, 15))
        self.assertEqual(deadline_for(date(2025, 12, 31)), date(2026, 1, 31))


class TriageStoreTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.path = self.dir / "triage.json"

    def tearDown(self):
        self._tmp.cleanup()

    def test_empty_when_no_file(self):
        store = TriageStore(self.path)
        self.assertEqual(store.get("shop.test")["status"], "")
        self.assertFalse(self.path.exists())

    def test_update_persists_across_instances(self):
        TriageStore(self.path).update("shop.test", status="Delete", notes="old account",
                                      request_sent="2025-01-31")
        rec = TriageStore(self.path).get("shop.test")
        self.assertEqual(rec["status"], "Delete")
        self.assertEqual(rec["notes"], "old account")
        self.assertEqual(rec["request_sent"], "2025-01-31")
        self.assertEqual(rec["deadline"], "2025-02-28")

    def test_send_to_must_be_an_address_or_empty(self):
        store = TriageStore(self.path)
        self.assertEqual(store.update("shop.test", send_to=" privacy@shop.test ")["send_to"],
                         "privacy@shop.test")
        self.assertEqual(store.update("shop.test", send_to="")["send_to"], "")
        with self.assertRaises(TriageError):
            store.update("shop.test", send_to="not an address")

    def test_partial_update_keeps_other_fields(self):
        store = TriageStore(self.path)
        store.update("shop.test", status="Keep", notes="fine")
        store.update("shop.test", status="Access request")
        rec = store.get("shop.test")
        self.assertEqual(rec["status"], "Access request")
        self.assertEqual(rec["notes"], "fine")

    def test_empty_string_clears_a_field(self):
        store = TriageStore(self.path)
        store.update("shop.test", request_sent="2025-03-01")
        store.update("shop.test", request_sent="")
        self.assertEqual(store.get("shop.test")["deadline"], "")

    def test_rejects_unknown_status(self):
        with self.assertRaises(TriageError):
            TriageStore(self.path).update("shop.test", status="Maybe")

    def test_rejects_bad_date(self):
        with self.assertRaises(TriageError):
            TriageStore(self.path).update("shop.test", request_sent="31/01/2025")

    def test_rejects_unknown_fields(self):
        with self.assertRaises(TriageError):
            TriageStore(self.path).update("shop.test", domain="evil.test")

    def test_rejects_long_notes(self):
        with self.assertRaises(TriageError):
            TriageStore(self.path).update("shop.test", notes="x" * (MAX_NOTES_LENGTH + 1))

    def test_rejects_empty_key(self):
        with self.assertRaises(TriageError):
            TriageStore(self.path).update("", status="Keep")

    def test_corrupt_file_is_not_overwritten(self):
        self.path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(TriageError):
            TriageStore(self.path)
        self.assertEqual(self.path.read_text(encoding="utf-8"), "{not json")

    def test_unknown_schema_is_not_overwritten(self):
        self.path.write_text(json.dumps({"schema_version": 99, "companies": {}}), encoding="utf-8")
        with self.assertRaises(TriageError):
            TriageStore(self.path)

    def test_no_temp_files_left_behind(self):
        TriageStore(self.path).update("shop.test", status="Keep")
        TriageStore(self.path).update("other.test", status="Keep")
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["triage.json"])

    @unittest.skipUnless(os.name == "posix", "file modes are POSIX-only")
    def test_file_is_private_to_owner(self):
        TriageStore(self.path).update("shop.test", status="Keep")
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)

    def test_all_returns_every_saved_company(self):
        store = TriageStore(self.path)
        store.update("a.test", status="Keep")
        store.update("b.test", status="Delete")
        self.assertEqual(set(store.all()), {"a.test", "b.test"})

    def test_send_to_many_saves_all_and_keeps_other_fields(self):
        store = TriageStore(self.path)
        store.update("a.test", status="Delete", notes="mine", send_to="old@a.test")
        self.assertEqual(store.set_send_to_many({"a.test": " privacy@a.test ", "b.test": "dpo@b.test"}), 2)
        reloaded = TriageStore(self.path)
        self.assertEqual(reloaded.get("a.test")["send_to"], "privacy@a.test")
        self.assertEqual(reloaded.get("a.test")["notes"], "mine")
        self.assertEqual(reloaded.get("a.test")["status"], "Delete")
        self.assertEqual(reloaded.get("b.test")["send_to"], "dpo@b.test")

    def test_send_to_many_one_bad_address_changes_nothing(self):
        store = TriageStore(self.path)
        store.update("a.test", send_to="old@a.test")
        for bad in ({"a.test": "privacy@a.test", "b.test": "not an address"},
                    {"a.test": "privacy@a.test", "b.test": ""},
                    {"a.test": "privacy@a.test", "": "p@x.test"},
                    {"a.test": 5}, {}, ["a.test"]):
            with self.subTest(bad=bad):
                with self.assertRaises(TriageError):
                    store.set_send_to_many(bad)
                self.assertEqual(TriageStore(self.path).get("a.test")["send_to"], "old@a.test")

    def test_send_to_many_refuses_when_a_saved_address_changed(self):
        store = TriageStore(self.path)
        store.update("a.test", send_to="typed@a.test")
        for expected in ({"a.test": "", "b.test": ""}, {"a.test": "typed@a.test"},
                         {"a.test": "typed@a.test", "b.test": "x@b.test"}):
            with self.subTest(expected=expected):
                with self.assertRaises(TriageError):
                    store.set_send_to_many({"a.test": "ai@a.test", "b.test": "ai@b.test"}, expected)
                self.assertEqual(TriageStore(self.path).get("a.test")["send_to"], "typed@a.test")
                self.assertEqual(TriageStore(self.path).get("b.test")["send_to"], "")
        self.assertEqual(store.set_send_to_many({"a.test": "ai@a.test", "b.test": "ai@b.test"},
                                                {"a.test": "typed@a.test", "b.test": ""}), 2)


if __name__ == "__main__":
    unittest.main()
