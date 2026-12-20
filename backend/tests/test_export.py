"""CSV export. Checks encoding, delimiters and the formula guard."""

import csv
import io
import unittest

from forgetme.export import AI_FIELDS, to_csv_bytes

FIELDS = ["domain", "sender_name", "emails"]


def parse(data, delimiter):
    text = data.decode("utf-8-sig")
    return list(csv.reader(io.StringIO(text), delimiter=delimiter))


class ExportTests(unittest.TestCase):
    def test_utf8_bom_for_excel(self):
        data = to_csv_bytes([], FIELDS)
        self.assertTrue(data.startswith(b"\xef\xbb\xbf"))

    def test_comma_delimiter(self):
        rows = [{"domain": "shop.test", "sender_name": "München Shop", "emails": 3}]
        self.assertEqual(parse(to_csv_bytes(rows, FIELDS, "comma"), ","),
                         [FIELDS, ["shop.test", "München Shop", "3"]])

    def test_semicolon_delimiter(self):
        rows = [{"domain": "shop.test", "sender_name": "Smith, Jo", "emails": 3}]
        data = to_csv_bytes(rows, FIELDS, "semicolon")
        self.assertEqual(parse(data, ";"), [FIELDS, ["shop.test", "Smith, Jo", "3"]])

    def test_unknown_delimiter_rejected(self):
        with self.assertRaises(ValueError):
            to_csv_bytes([], FIELDS, "tab")

    def test_formula_cells_are_neutralised(self):
        rows = [{"domain": "x.test", "sender_name": '=HYPERLINK("http://evil.test")',
                 "emails": -5},
                {"domain": "y.test", "sender_name": "@SUM(A1)", "emails": 0},
                {"domain": "z.test", "sender_name": "+cmd", "emails": 1},
                {"domain": "w.test", "sender_name": "\t=cmd", "emails": 1}]
        out = parse(to_csv_bytes(rows, FIELDS, "comma"), ",")
        self.assertEqual(out[1][1], "'=HYPERLINK(\"http://evil.test\")")
        self.assertEqual(out[2][1], "'@SUM(A1)")
        self.assertEqual(out[3][1], "'+cmd")
        self.assertEqual(out[4][1], "'\t=cmd")
        self.assertEqual(out[1][2], "-5")  # numbers are left alone

    def test_missing_fields_become_empty(self):
        out = parse(to_csv_bytes([{"domain": "a.test"}], FIELDS, "comma"), ",")
        self.assertEqual(out[1], ["a.test", "", ""])

    def test_extra_keys_are_ignored(self):
        out = parse(to_csv_bytes([{"domain": "a.test", "secret": "x"}], FIELDS, "comma"), ",")
        self.assertEqual(len(out[0]), len(FIELDS))
        self.assertNotIn("x", out[1])


class AiExportTests(unittest.TestCase):
    def test_ai_columns_have_blank_fill_in_columns(self):
        rows = [{"domain": "shop.test", "sender_name": "Shop", "status": "Delete", "emails": 2}]
        out = parse(to_csv_bytes(rows, AI_FIELDS, "comma"), ",")
        self.assertEqual(out[0], ["domain", "sender_name", "status", "emails",
                                  "privacy_email", "source_url", "confidence"])
        self.assertEqual(out[1], ["shop.test", "Shop", "Delete", "2", "", "", ""])

    def test_ai_export_leaves_out_addresses_subjects_and_notes(self):
        row = {"domain": "shop.test", "sender_name": "Shop", "sender_addresses": "anna@shop.test",
               "sent_to_address": "you@example.com", "example_subjects": "Your receipt",
               "notes": "private note"}
        out = parse(to_csv_bytes([row], AI_FIELDS, "semicolon"), ";")
        text = "\n".join(";".join(line) for line in out)
        for private in ("anna@shop.test", "you@example.com", "Your receipt", "private note"):
            self.assertNotIn(private, text)

    def test_ai_export_uses_the_same_formula_guard(self):
        rows = [{"domain": "x.test", "sender_name": "=cmd"}]
        out = parse(to_csv_bytes(rows, AI_FIELDS, "comma"), ",")
        self.assertEqual(out[1][1], "'=cmd")


if __name__ == "__main__":
    unittest.main()
