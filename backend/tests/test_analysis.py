"""Tests for forgetme.analysis. Synthetic fixtures only (see synth.py)."""

import io
import unittest

from forgetme import analysis as a
from synth import mbox, message, standard


def headers_of(data):
    return list(a.iter_headers(io.BytesIO(data)))


def run(data, **kwargs):
    agg = a.Aggregator(**kwargs)
    for h in a.iter_headers(io.BytesIO(data)):
        agg.add(h)
    return agg


class DecodeTests(unittest.TestCase):
    def test_base64_utf8(self):
        self.assertEqual(a.decode("=?UTF-8?B?QmVzdMOkdGlndW5n?="), "Bestätigung")

    def test_quoted_printable_utf8(self):
        self.assertEqual(a.decode("=?UTF-8?Q?Gr=C3=BC=C3=9Fe?="), "Grüße")

    def test_iso_8859_1(self):
        self.assertEqual(a.decode("=?ISO-8859-1?Q?M=FCnchen?="), "München")

    def test_plain_and_empty(self):
        self.assertEqual(a.decode("Plain text"), "Plain text")
        self.assertEqual(a.decode(""), "")
        self.assertEqual(a.decode(None), "")


class BaseDomainTests(unittest.TestCase):
    def test_subdomains_collapse(self):
        self.assertEqual(a.base_domain("mail.news.amazon.de"), "amazon.de")

    def test_multi_part_suffix_keeps_three_labels(self):
        self.assertEqual(a.base_domain("shop.example.co.uk"), "example.co.uk")
        self.assertEqual(a.base_domain("store.example.com.au"), "example.com.au")

    def test_two_labels_unchanged(self):
        self.assertEqual(a.base_domain("example.test"), "example.test")

    def test_single_label_and_case(self):
        self.assertEqual(a.base_domain("LOCALHOST"), "localhost")
        self.assertEqual(a.base_domain("Mail.Example.TEST."), "example.test")


class IterHeadersTests(unittest.TestCase):
    def test_counts_messages_lf(self):
        data = mbox(message(standard(subject="one")), message(standard(subject="two")))
        self.assertEqual(len(headers_of(data)), 2)

    def test_counts_messages_crlf(self):
        data = mbox(message(standard(subject="one"), crlf=True),
                    message(standard(subject="two"), crlf=True))
        hs = headers_of(data)
        self.assertEqual(len(hs), 2)
        self.assertEqual(hs[0].get("Subject"), "one")

    def test_body_is_never_parsed_as_headers(self):
        body = "Subject: SECRET BODY HEADER\nFrom: fake@example.test\n"
        hs = headers_of(message(standard(subject="real"), body=body))
        self.assertEqual(len(hs), 1)
        self.assertEqual(hs[0].get("Subject"), "real")
        self.assertNotIn("SECRET", str(hs[0].get("Subject")))

    def test_unescaped_from_line_after_blank_starts_a_message(self):
        # mboxrd escapes body lines as ">From "; an unescaped one is a boundary.
        body = "Intro.\n\nFrom someone at example.test on a Monday\nmore text\n"
        data = mbox(message(standard(subject="first"), body=body))
        hs = headers_of(data)
        self.assertEqual(len(hs), 2)
        self.assertEqual(hs[0].get("Subject"), "first")

    def test_escaped_from_line_does_not_start_a_message(self):
        body = "Intro.\n\n>From someone at example.test on a Monday\n"
        self.assertEqual(len(headers_of(mbox(message(standard(), body=body)))), 1)

    def test_message_with_no_headers_is_still_counted(self):
        empty = b"From MAILER-DAEMON Mon Jan  1 00:00:00 2024\n\nbody only\n\n"
        data = mbox(empty, message(standard(subject="after")))
        hs = headers_of(data)
        self.assertEqual(len(hs), 2)
        self.assertEqual(hs[1].get("Subject"), "after")

    def test_truncated_final_message_is_kept(self):
        data = b"From MAILER-DAEMON Mon Jan  1 00:00:00 2024\nFrom: a@example.test\nSubject: cut"
        hs = headers_of(data)
        self.assertEqual(len(hs), 1)
        self.assertEqual(hs[0].get("From"), "a@example.test")

    def test_empty_file(self):
        self.assertEqual(headers_of(b""), [])

    def test_folded_header_is_unfolded(self):
        data = (b"From MAILER-DAEMON Mon Jan  1 00:00:00 2024\n"
                b"From: shop@example.test\n"
                b"Subject: first line\n"
                b"  second line\n"
                b"\nbody\n")
        hs = headers_of(data)
        self.assertEqual(a.decode(hs[0].get("Subject")), "first line second line")


class AggregatorTests(unittest.TestCase):
    def test_sent_label_is_skipped(self):
        data = mbox(message(standard(labels="Sent,Inbox")),
                    message(standard(labels="Inbox")))
        agg = run(data)
        self.assertEqual(agg.skipped_sent, 1)
        self.assertEqual(agg.stats["shop.test"]["count"], 1)

    def test_own_address_is_skipped_when_given(self):
        data = mbox(message(standard(sender="Me <me@example.test>")),
                    message(standard()))
        agg = run(data, my_addresses=["ME@example.test"])
        self.assertEqual(agg.skipped_sent, 1)
        self.assertEqual(len(agg.stats), 1)

    def test_personal_webmail_skipped_by_default(self):
        data = mbox(message(standard(sender="Friend <friend@gmail.com>")))
        agg = run(data)
        self.assertEqual(agg.skipped_personal, 1)
        self.assertEqual(len(agg.stats), 0)

    def test_personal_webmail_included_on_request(self):
        data = mbox(message(standard(sender="Friend <friend@gmail.com>")))
        agg = run(data, include_personal=True)
        self.assertIn("gmail.com", agg.stats)

    def test_missing_or_invalid_sender(self):
        data = mbox(message([("Subject", "no from")]),
                    message(standard(sender="undisclosed-recipients")))
        agg = run(data)
        self.assertEqual(agg.no_sender, 2)
        self.assertEqual(len(agg.stats), 0)

    def test_encoded_sender_name_and_most_common_name(self):
        encoded = "=?UTF-8?Q?M=C3=BCnchen_Shop?= <info@shop.example.test>"
        data = mbox(message(standard(sender=encoded)),
                    message(standard(sender=encoded)),
                    message(standard(sender="Other <info@shop.example.test>")))
        row = a.company_rows(run(data))[0]
        self.assertEqual(row["sender_name"], "München Shop")
        self.assertEqual(row["emails"], 3)

    def test_multilingual_account_signal(self):
        data = mbox(message(standard(subject="=?UTF-8?Q?Best=C3=A4tigen_Sie_Ihre_Registrierung?=")),
                    message(standard(subject="Bienvenue chez nous")),
                    message(standard(subject="Weekly newsletter")))
        row = a.company_rows(run(data))[0]
        self.assertEqual(row["likely_account"], "yes")
        self.assertEqual(row["account_signal_emails"], 2)

    def test_no_account_signal_means_blank_flag(self):
        row = a.company_rows(run(mbox(message(standard(subject="Sale today")))))[0]
        self.assertEqual(row["likely_account"], "")
        self.assertEqual(row["account_signal_emails"], 0)

    def test_recipients_use_all_delivered_to_headers(self):
        data = mbox(message(standard(extra=[("Delivered-To", "one@example.test"),
                                            ("Delivered-To", "two@example.test")])))
        row = a.company_rows(run(data))[0]
        self.assertEqual(row["sent_to_address"], "one@example.test; two@example.test")

    def test_recipients_fall_back_to_to(self):
        data = mbox(message(standard(to="Me <me@example.test>")))
        row = a.company_rows(run(data))[0]
        self.assertEqual(row["sent_to_address"], "me@example.test")

    def test_gmail_category_from_labels(self):
        data = mbox(message(standard(labels="Inbox,Category Promotions")),
                    message(standard(labels="Category Promotions")))
        row = a.company_rows(run(data))[0]
        self.assertEqual(row["gmail_category"], "promotions")

    def test_dates_normalised_to_utc(self):
        # 01:30 on 1 Jan at +0200 is 23:30 on 31 Dec UTC.
        data = mbox(message(standard(date="Mon, 01 Jan 2024 01:30:00 +0200")))
        row = a.company_rows(run(data))[0]
        self.assertEqual(row["first_seen"], "2023-12-31")
        self.assertEqual(row["last_seen"], "2023-12-31")

    def test_first_and_last_seen_span_messages(self):
        data = mbox(message(standard(date="Wed, 10 May 2017 08:00:00 +0000")),
                    message(standard(date="Fri, 02 Feb 2024 08:00:00 +0000")),
                    message(standard(date="Tue, 15 Mar 2022 08:00:00 +0000")))
        row = a.company_rows(run(data))[0]
        self.assertEqual(row["first_seen"], "2017-05-10")
        self.assertEqual(row["last_seen"], "2024-02-02")

    def test_bad_dates_are_ignored_not_fatal(self):
        data = mbox(message(standard(date="not a date")),
                    message([("From", "shop@shop.test"), ("Subject", "no date")]),
                    message(standard(date="Mon, 01 Jan 2024 10:00:00 +0000")))
        agg = run(data)
        row = a.company_rows(agg)[0]
        self.assertEqual(row["emails"], 3)
        self.assertEqual(row["first_seen"], "2024-01-01")
        self.assertEqual(row["last_seen"], "2024-01-01")

    def test_subjects_not_kept_by_default(self):
        data = mbox(message(standard(subject="Your receipt")))
        agg = run(data)
        self.assertEqual(agg.stats["shop.test"]["subjects"], [])
        self.assertNotIn("example_subjects", a.company_rows(agg)[0])

    def test_subjects_kept_when_requested(self):
        data = mbox(message(standard(subject="Your receipt")),
                    message(standard(subject="Your receipt")),
                    message(standard(subject="Shipped")))
        row = a.company_rows(run(data, keep_subjects=True))[0]
        self.assertEqual(row["example_subjects"], "Your receipt | Shipped")

    def test_row_has_triage_columns(self):
        row = a.company_rows(run(mbox(message(standard()))))[0]
        for key in ("action", "request_sent", "deadline", "status"):
            self.assertEqual(row[key], "")

    def test_likely_accounts_sort_first(self):
        data = mbox(message(standard(sender="a <a@big.test>")),
                    message(standard(sender="a <a@big.test>")),
                    message(standard(sender="a <a@big.test>")),
                    message(standard(sender="b <b@small.test>", subject="Welcome")))
        rows = a.company_rows(run(data))
        self.assertEqual(rows[0]["domain"], "small.test")
        self.assertEqual(rows[1]["domain"], "big.test")


if __name__ == "__main__":
    unittest.main()
