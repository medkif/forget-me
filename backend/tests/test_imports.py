"""Import of the AI's privacy-email file. Synthetic rows with .test domains only."""

import unittest

from forgetme.export import AI_FIELDS, to_csv_bytes
from forgetme.imports import (MAX_IMPORT_BYTES, MAX_IMPORT_ROWS, SKIP_AMBIGUOUS, SKIP_COLUMNS,
                               SKIP_DUPLICATE, SKIP_NOT_EMAIL, SKIP_UNKNOWN, CsvImportError,
                               build_import_preview, read_ai_csv)

HEADER = ",".join(AI_FIELDS)


def company(domain, name, key=None, send_to="", status="Delete"):
    return {"key": key or domain, "domain": domain, "sender_name": name, "send_to": send_to,
            "status": status}


def csv_text(*lines, header=HEADER):
    return ("\n".join((header,) + lines) + "\n").encode("utf-8")


class ReadTests(unittest.TestCase):
    def test_reads_the_app_export_with_the_address_filled_in(self):
        rows = [{"domain": "shop.test", "sender_name": "Shop, Inc", "status": "Delete", "emails": 2,
                 "privacy_email": "privacy@shop.test", "source_url": "https://shop.test/privacy",
                 "confidence": "high"}]
        for delimiter in ("comma", "semicolon"):
            with self.subTest(delimiter=delimiter):
                parsed = read_ai_csv(to_csv_bytes(rows, AI_FIELDS, delimiter))
                self.assertEqual(len(parsed), 1)
                line, row = parsed[0]
                self.assertEqual(line, 2)
                self.assertEqual(row["sender_name"], "Shop, Inc")
                self.assertEqual(row["privacy_email"], "privacy@shop.test")

    def test_without_bom_and_with_crlf(self):
        data = (HEADER + "\r\nshop.test,Shop,Delete,2,privacy@shop.test,,\r\n").encode("utf-8")
        self.assertEqual(read_ai_csv(data)[0][1]["domain"], "shop.test")

    def test_blank_lines_are_left_out(self):
        rows = read_ai_csv(csv_text("", "shop.test,Shop,Delete,2,privacy@shop.test,,", ",,,,,,"))
        self.assertEqual(len(rows), 1)

    def test_other_columns_are_refused(self):
        for header in ("domain,privacy_email", HEADER + ",extra", ",".join(reversed(AI_FIELDS)),
                       "name,address,notes"):
            with self.subTest(header=header):
                with self.assertRaises(CsvImportError):
                    read_ai_csv(csv_text("shop.test,privacy@shop.test", header=header))

    def test_header_cells_may_have_spaces(self):
        header = ", ".join(AI_FIELDS)
        self.assertEqual(len(read_ai_csv(csv_text("a.test,A,Delete,1,p@a.test,,", header=header))), 1)

    def test_empty_file_is_refused(self):
        for data in (b"", b"\xef\xbb\xbf"):
            with self.assertRaises(CsvImportError):
                read_ai_csv(data)

    def test_not_utf8_is_refused(self):
        with self.assertRaises(CsvImportError):
            read_ai_csv(HEADER.encode("utf-8") + b"\nm\xfcnchen.test,M,Delete,1,,,\n")

    def test_binary_is_refused(self):
        with self.assertRaises(CsvImportError):
            read_ai_csv(csv_text("a.test,A\0,Delete,1,,,"))

    def test_too_large_is_refused(self):
        with self.assertRaises(CsvImportError):
            read_ai_csv(b"x" * (MAX_IMPORT_BYTES + 1))

    def test_too_many_rows_is_refused(self):
        lines = [f"s{i}.test,S,Delete,1,,," for i in range(MAX_IMPORT_ROWS + 1)]
        with self.assertRaises(CsvImportError):
            read_ai_csv(csv_text(*lines))

    def test_broken_quoting_is_refused(self):
        with self.assertRaises(CsvImportError):
            read_ai_csv(csv_text('a.test,"A"x,Delete,1,,,'))

    def test_short_row_is_kept_as_unusable(self):
        self.assertEqual(read_ai_csv(csv_text("a.test,A,p@a.test")), [(2, None)])


class PreviewTests(unittest.TestCase):
    def preview(self, lines, companies):
        return build_import_preview(read_ai_csv(csv_text(*lines)), companies)

    def test_new_address_is_offered_as_add(self):
        out = self.preview(["shop.test,Shop,Delete,2,privacy@shop.test,https://shop.test/p,high"],
                           [company("shop.test", "Shop")])
        self.assertEqual(out["rows"], [{"key": "shop.test", "domain": "shop.test", "company": "Shop",
                                        "current": "", "address": "privacy@shop.test",
                                        "action": "add"}])
        self.assertEqual(out["skipped"], [])

    def test_different_saved_address_is_offered_as_replace(self):
        out = self.preview(["shop.test,Shop,Delete,2,dpo@shop.test,,"],
                           [company("shop.test", "Shop", send_to="privacy@shop.test")])
        self.assertEqual(out["rows"][0]["action"], "replace")
        self.assertEqual(out["rows"][0]["current"], "privacy@shop.test")

    def test_same_saved_address_is_only_counted(self):
        out = self.preview(["shop.test,Shop,Delete,2,Privacy@Shop.test,,"],
                           [company("shop.test", "Shop", send_to="privacy@shop.test")])
        self.assertEqual(out["rows"], [])
        self.assertEqual(out["unchanged"], 1)

    def test_blank_address_is_listed_as_not_found(self):
        out = self.preview(["shop.test,Shop,Delete,2,,,"], [company("shop.test", "Shop")])
        self.assertEqual(out["rows"], [])
        self.assertEqual(out["no_address"], ["shop.test"])

    def test_confidence_and_source_are_not_used(self):
        out = self.preview(["shop.test,Shop,Delete,2,privacy@shop.test,,low"],
                           [company("shop.test", "Shop")])
        self.assertEqual(len(out["rows"]), 1)
        self.assertNotIn("confidence", out["rows"][0])

    def test_invalid_address_is_skipped(self):
        for bad in ("not an address", "privacy@", "a@b.test,c@d.test", "=HYPERLINK(1)@x.test"):
            with self.subTest(bad=bad):
                row = 'shop.test,Shop,Delete,2,"' + bad + '",,'
                out = self.preview([row], [company("shop.test", "Shop")])
                self.assertEqual(out["rows"], [])
                self.assertEqual(out["skipped"][0]["reason"], SKIP_NOT_EMAIL)

    def test_company_not_decided_delete_is_skipped(self):
        out = self.preview(["other.test,Other,Delete,1,privacy@other.test,,"],
                           [company("shop.test", "Shop")])
        self.assertEqual(out["skipped"], [{"line": 2, "domain": "other.test", "reason": SKIP_UNKNOWN}])

    def test_shared_email_service_domain_matches_on_sender_name(self):
        companies = [company("esp.test", "Shop A", key="esp.test|Shop A"),
                     company("esp.test", "Shop B", key="esp.test|Shop B")]
        out = self.preview(["esp.test,Shop B,Delete,1,privacy@b.test,,"], companies)
        self.assertEqual(out["rows"][0]["key"], "esp.test|Shop B")

    def test_shared_domain_with_changed_name_is_skipped_as_ambiguous(self):
        companies = [company("esp.test", "Shop A", key="esp.test|Shop A"),
                     company("esp.test", "Shop B", key="esp.test|Shop B")]
        out = self.preview(["esp.test,Shop,Delete,1,privacy@b.test,,"], companies)
        self.assertEqual(out["skipped"][0]["reason"], SKIP_AMBIGUOUS)

    def test_shared_domain_is_not_matched_on_domain_alone_when_others_are_not_delete(self):
        # B was decided Delete at export, then changed to Keep. Its row must not land on A.
        companies = [company("esp.test", "Shop A", key="esp.test|Shop A"),
                     company("esp.test", "Shop B", key="esp.test|Shop B", status="Keep")]
        out = self.preview(["esp.test,Shop B,Delete,1,privacy@b.test,,",
                            "esp.test,Shop A,Delete,1,privacy@a.test,,"], companies)
        self.assertEqual([(r["key"], r["address"]) for r in out["rows"]],
                         [("esp.test|Shop A", "privacy@a.test")])
        self.assertEqual(out["skipped"][0]["reason"], SKIP_UNKNOWN)

    def test_renamed_row_on_a_shared_domain_is_ambiguous_even_if_one_is_delete(self):
        companies = [company("esp.test", "Shop A", key="esp.test|Shop A"),
                     company("esp.test", "Shop B", key="esp.test|Shop B", status="")]
        out = self.preview(["esp.test,Shop A Ltd,Delete,1,privacy@a.test,,"], companies)
        self.assertEqual(out["skipped"][0]["reason"], SKIP_AMBIGUOUS)

    def test_unique_domain_matches_even_if_the_ai_changed_the_name(self):
        out = self.preview(["SHOP.test,Shop Ltd,Delete,2,privacy@shop.test,,"],
                           [company("shop.test", "Shop")])
        self.assertEqual(out["rows"][0]["key"], "shop.test")

    def test_formula_guard_apostrophe_is_undone_for_matching(self):
        out = self.preview(["x.test,'=Shop,Delete,1,privacy@x.test,,",
                            "y.test,'=Shop,Delete,1,privacy@y.test,,"],
                           [company("x.test", "=Shop"), company("y.test", "=Shop")])
        self.assertEqual([r["key"] for r in out["rows"]], ["x.test", "y.test"])

    def test_second_row_for_a_company_is_skipped(self):
        out = self.preview(["shop.test,Shop,Delete,2,privacy@shop.test,,",
                            "shop.test,Shop,Delete,2,dpo@shop.test,,"],
                           [company("shop.test", "Shop")])
        self.assertEqual([r["address"] for r in out["rows"]], ["privacy@shop.test"])
        self.assertEqual(out["skipped"][0]["reason"], SKIP_DUPLICATE)
        self.assertEqual(out["skipped"][0]["line"], 3)

    def test_row_with_wrong_column_count_is_skipped(self):
        out = self.preview(["shop.test,privacy@shop.test"], [company("shop.test", "Shop")])
        self.assertEqual(out["skipped"][0]["reason"], SKIP_COLUMNS)

    def test_long_untrusted_domain_is_shortened_in_the_reason(self):
        out = self.preview(["x" * 500 + ".test,X,Delete,1,p@x.test,,"], [])
        self.assertLessEqual(len(out["skipped"][0]["domain"]), 101)


if __name__ == "__main__":
    unittest.main()
