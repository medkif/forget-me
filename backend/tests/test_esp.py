"""ESP detection and real-sender resolution. Synthetic fixtures only."""

import io
import unittest

from forgetme import analysis as a
from forgetme.domains import is_esp
from forgetme.esp import candidate_domains
from synth import mbox, message, standard


def run(data):
    agg = a.Aggregator()
    for h in a.iter_headers(io.BytesIO(data)):
        agg.add(h)
    return agg


class IsEspTests(unittest.TestCase):
    def test_known_providers(self):
        for d in ("amazonses.com", "sendgrid.net", "mcsv.net", "mandrillapp.com"):
            self.assertTrue(is_esp(d), d)

    def test_campaign_monitor_pattern(self):
        self.assertTrue(is_esp("cmail12.com"))
        self.assertFalse(is_esp("cmail.com"))
        self.assertFalse(is_esp("cmailx.com"))

    def test_ordinary_domains_are_not_esps(self):
        self.assertFalse(is_esp("shop.test"))
        self.assertFalse(is_esp("example.test"))


class CandidateTests(unittest.TestCase):
    def test_priority_reply_to_then_unsubscribe_then_sender(self):
        h = a.iter_headers(io.BytesIO(b"From x\n"
                                      b"Reply-To: Help <help@reply.test>\n"
                                      b"List-Unsubscribe: <https://unsub.list.test/x>, <mailto:u@mail.test>\n"
                                      b"Sender: bounce@sender.test\n\n"))
        headers = next(h)
        self.assertEqual(candidate_domains(headers, a.decode),
                         ["reply.test", "list.test", "mail.test", "sender.test"])

    def test_list_unsubscribe_with_userinfo_and_port(self):
        h = next(a.iter_headers(io.BytesIO(
            b"From x\nList-Unsubscribe: <https://u:p@unsub.shop.test:8443/path?x=1>\n\n")))
        self.assertEqual(candidate_domains(h, a.decode), ["shop.test"])

    def test_missing_headers_give_no_candidates(self):
        h = next(a.iter_headers(io.BytesIO(b"From x\nSubject: hi\n\n")))
        self.assertEqual(candidate_domains(h, a.decode), [])


class ResolutionTests(unittest.TestCase):
    def test_reply_to_reveals_real_sender(self):
        data = mbox(message(standard(
            sender="Shop <orders@amazonses.com>",
            extra=[("Reply-To", "Help <help@realshop.test>")])))
        row = a.company_rows(run(data))[0]
        self.assertEqual(row["domain"], "realshop.test")
        self.assertEqual(row["via_esp"], "")

    def test_personal_reply_to_is_ignored(self):
        data = mbox(message(standard(
            sender="Shop <orders@sendgrid.net>",
            extra=[("Reply-To", "Me <me@gmail.com>"),
                   ("List-Unsubscribe", "<https://unsub.realshop.test/x>")])))
        row = a.company_rows(run(data))[0]
        self.assertEqual(row["domain"], "realshop.test")

    def test_unresolved_esp_keeps_name_separate(self):
        data = mbox(message(standard(sender="Alpha Store <a@amazonses.com>")),
                    message(standard(sender="Beta Store <b@amazonses.com>")),
                    message(standard(sender="Alpha Store <a@amazonses.com>")))
        rows = a.company_rows(run(data))
        self.assertEqual(len(rows), 2)
        alpha = [r for r in rows if r["sender_name"] == "Alpha Store"][0]
        self.assertEqual(alpha["domain"], "amazonses.com")
        self.assertEqual(alpha["via_esp"], "yes")
        self.assertEqual(alpha["emails"], 2)

    def test_resolved_esp_mail_merges_with_direct_mail(self):
        data = mbox(message(standard(sender="Shop <info@realshop.test>")),
                    message(standard(sender="Shop <orders@amazonses.com>",
                                     extra=[("Reply-To", "x@realshop.test")])))
        rows = a.company_rows(run(data))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["emails"], 2)


if __name__ == "__main__":
    unittest.main()
