"""
Sent-mail and follow-up checks. Synthetic mail only (example.test / shop.test addresses).
"""

import io
import unittest
from datetime import date

import forgetme.analysis as a
from forgetme.followup import follow_up, mail_since, sent_check
from synth import mbox, message, standard

ME = "me@example.test"


def run(data):
    agg = a.Aggregator()
    for h in a.iter_headers(io.BytesIO(data)):
        agg.add(h)
    return agg


def received(sender, date_text, subject="Newsletter"):
    return message(standard(sender=sender, subject=subject, date=date_text, labels="Inbox"))


def sent(to, date_text):
    return message(standard(sender=f"Me <{ME}>", subject="Privacy request", to=to,
                            date=date_text, labels="Sent"))


def record(request="", send_to="", deadline=""):
    return {"request_sent": request, "send_to": send_to, "deadline": deadline}


def row_for(data, key="shop.test"):
    return next(r for r in a.company_rows(run(data)) if r["key"] == key)


class AnalysisRecordsTests(unittest.TestCase):
    def test_sent_mail_is_counted_and_recipients_recorded(self):
        data = mbox(sent("privacy@shop.test", "Tue, 05 Mar 2024 10:00:00 +0000"),
                    received("Shop <orders@shop.test>", "Wed, 06 Mar 2024 10:00:00 +0000"))
        agg = run(data)
        self.assertEqual(agg.sent_total, 1)
        self.assertEqual(dict(agg.sent_addresses["privacy@shop.test"]), {"2024-03-05": 1})
        self.assertEqual(dict(agg.sent_domains["shop.test"]), {"2024-03-05": 1})
        self.assertEqual(agg.latest_day, "2024-03-06")

    def test_summary_counts_sent_messages(self):
        from forgetme.view import build_view
        from datetime import date as _date
        data = mbox(sent("privacy@shop.test", "Tue, 05 Mar 2024 10:00:00 +0000"),
                    received("Shop <orders@shop.test>", "Wed, 06 Mar 2024 10:00:00 +0000"))
        agg = run(data)
        view = build_view(a.company_rows(agg), agg.total, lambda key: {
            "status": "", "notes": "", "request_sent": "", "deadline": "", "send_to": ""},
            _date(2024, 3, 10), sent_total=agg.sent_total, latest_day=agg.latest_day)
        self.assertEqual(view["summary"]["sent_messages"], 1)

    def test_sent_mail_does_not_become_a_company(self):
        data = mbox(sent("privacy@shop.test", "Tue, 05 Mar 2024 10:00:00 +0000"))
        self.assertEqual(a.company_rows(run(data)), [])

    def test_recipient_in_cc_counts_too(self):
        data = mbox(message(standard(sender=f"Me <{ME}>", to="x@other.test", date="Tue, 05 Mar 2024 10:00:00 +0000",
                                     labels="Sent", extra=[("Cc", "Privacy <privacy@shop.test>")])))
        self.assertEqual(run(data).sent_domains["shop.test"], {"2024-03-05": 1})

    def test_received_days_and_deletion_hints_are_counted_per_day(self):
        data = mbox(received("Shop <orders@shop.test>", "Wed, 06 Mar 2024 10:00:00 +0000",
                             subject="Your data has been deleted"),
                    received("Shop <orders@shop.test>", "Wed, 06 Mar 2024 11:00:00 +0000"))
        row = row_for(data)
        self.assertEqual(row["incoming_days"], {"2024-03-06": 2})
        self.assertEqual(row["confirm_days"], {"2024-03-06": 1})

    def test_sent_addresses_are_attached_to_their_company_only(self):
        data = mbox(sent("privacy@shop.test", "Tue, 05 Mar 2024 10:00:00 +0000"),
                    sent("friend@other.test", "Tue, 05 Mar 2024 10:00:00 +0000"),
                    received("Shop <orders@shop.test>", "Wed, 06 Mar 2024 10:00:00 +0000"))
        row = row_for(data)
        self.assertEqual(row["sent_addr_days"], {"privacy@shop.test": {"2024-03-05": 1}})
        self.assertEqual(row["sent_days"], {"2024-03-05": 1})


class SentCheckTests(unittest.TestCase):
    def setUp(self):
        self.row = {
            "domain": "shop.test",
            "sent_days": {"2024-03-05": 1},
            "sent_addr_days": {"privacy@shop.test": {"2024-03-05": 1}},
        }

    def test_no_request_date_means_nothing_to_check(self):
        self.assertEqual(sent_check(self.row, record(), 5, "2024-06-01"), "")

    def test_export_without_sent_mail_says_so(self):
        self.assertIn("No sent mail in this export", sent_check(self.row, record("2024-03-01"), 0, "2024-06-01"))

    def test_export_ending_before_the_request_says_so(self):
        self.assertIn("ends before the request date",
                      sent_check(self.row, record("2024-07-01"), 1, "2024-06-01"))

    def test_sent_to_company_after_request_is_found(self):
        self.assertEqual(sent_check(self.row, record("2024-03-01"), 1, "2024-06-01"),
                         "Sent to shop.test on 2024-03-05.")

    def test_send_to_address_is_checked_when_saved(self):
        self.assertEqual(sent_check(self.row, record("2024-03-01", "privacy@shop.test"), 1, "2024-06-01"),
                         "Sent to privacy@shop.test on 2024-03-05.")

    def test_mail_before_the_request_does_not_count(self):
        self.assertIn("No sent mail to shop.test on or after 2024-03-10",
                      sent_check(self.row, record("2024-03-10"), 1, "2024-06-01"))

    def test_sent_mail_on_the_utc_day_before_the_request_counts(self):
        # Sent at 00:30 in Berlin on 2024-03-06 is 2024-03-05 in UTC, where Sent days are kept.
        self.assertEqual(sent_check(self.row, record("2024-03-06"), 1, "2024-06-01"),
                         "Sent to shop.test on 2024-03-05.")
        self.assertIn("No sent mail to shop.test on or after 2024-03-07",
                      sent_check(self.row, record("2024-03-07"), 1, "2024-06-01"))

    def test_export_ending_the_utc_day_before_the_request_can_still_show_it(self):
        self.assertEqual(sent_check(self.row, record("2024-03-06"), 1, "2024-03-05"),
                         "Sent to shop.test on 2024-03-05.")

    def test_other_address_at_the_company_is_not_the_saved_one(self):
        self.assertIn("No sent mail to dpo@shop.test",
                      sent_check(self.row, record("2024-03-01", "dpo@shop.test"), 1, "2024-06-01"))


class FollowUpTests(unittest.TestCase):
    def row(self, incoming=None, confirm=None):
        return {"incoming_days": incoming or {}, "confirm_days": confirm or {}}

    def test_no_request_gives_empty_fields(self):
        self.assertEqual(mail_since(self.row({"2024-03-06": 3}), record(), "2024-06-01"),
                         {"after_request": "", "follow_up": ""})

    def test_before_deadline_counts_mail_since_request(self):
        rec = record("2024-03-01", deadline="2024-04-01")
        out = mail_since(self.row({"2024-02-20": 9, "2024-03-06": 2}), rec, "2024-03-15")
        self.assertEqual(out["after_request"], 2)
        self.assertEqual(out["follow_up"], "Deadline 2024-04-01 not reached yet. 2 messages since the request, last on 2024-03-06.")

    def test_still_mailing_after_deadline_is_flagged(self):
        rec = record("2024-03-01", deadline="2024-04-01")
        out = mail_since(self.row({"2024-04-10": 1, "2024-03-06": 1}), rec, "2024-06-01")
        self.assertIn("Still sending after the deadline: 1 messages, last on 2024-04-10.", out["follow_up"])

    def test_mail_only_before_deadline_is_not_called_still_sending(self):
        rec = record("2024-03-01", deadline="2024-04-01")
        out = mail_since(self.row({"2024-03-06": 1}), rec, "2024-06-01")
        self.assertIn("none after the deadline", out["follow_up"])
        self.assertNotIn("Still sending", out["follow_up"])

    def test_silence_after_deadline(self):
        rec = record("2024-03-01", deadline="2024-04-01")
        out = mail_since(self.row({"2024-02-01": 5}), rec, "2024-06-01")
        self.assertEqual(out, {"after_request": 0, "follow_up": "No mail since the request, and the deadline has passed."})

    def test_deletion_looking_subject_is_pointed_out(self):
        rec = record("2024-03-01", deadline="2024-04-01")
        out = mail_since(self.row({"2024-03-06": 1}, {"2024-03-06": 1}), rec, "2024-06-01")
        self.assertIn("1 subject line(s) look like a deletion reply", out["follow_up"])

    def test_deletion_hint_before_request_is_ignored(self):
        rec = record("2024-03-01", deadline="2024-04-01")
        out = mail_since(self.row({}, {"2024-02-01": 1}), rec, "2024-06-01")
        self.assertNotIn("deletion reply", out["follow_up"])

    def test_follow_up_combines_both_checks(self):
        rec = record("2024-03-01", "privacy@shop.test", deadline="2024-04-01")
        row = {"domain": "shop.test", "incoming_days": {}, "confirm_days": {},
               "sent_days": {}, "sent_addr_days": {"privacy@shop.test": {"2024-03-05": 1}}}
        out = follow_up(row, rec, 1, "2024-06-01", "2024-06-01")
        self.assertEqual(out["sent_check"], "Sent to privacy@shop.test on 2024-03-05.")
        self.assertEqual(out["after_request"], 0)

    def test_today_is_compared_as_text_safely(self):
        # Mail dates are ISO strings, so a plain text comparison orders them correctly.
        rec = record("2024-12-31", deadline="2025-01-31")
        out = mail_since(self.row({"2025-01-02": 1}), rec, date(2025, 1, 15).isoformat())
        self.assertEqual(out["after_request"], 1)


if __name__ == "__main__":
    unittest.main()
