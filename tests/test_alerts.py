import json
import os
import unittest
from datetime import date
from unittest import mock

from yhzdeals import alerts as A
from yhzdeals import deals as D


def deal(key, price, pct, **kw):
    dest = key.split("|")[0]
    return {"key": key, "dest": dest, "city": dest, "country": "X", "price": price, "pct_below": pct,
            "usual_price": round(price / (1 - pct / 100)), "deal": True, "depart": "2027-02-10",
            "return": "2027-02-17", "airline": "WestJet", "stops": 0,
            "google_flights_url": "https://www.google.com/travel/flights?q=x", **kw}


class TestAlerts(unittest.TestCase):
    today = date(2026, 12, 20)

    def test_pick_threshold_and_dedupe(self):
        ev = [deal("LHR|1 week", 400, 45), deal("LHR|1 week", 420, 42), deal("YUL|1 week", 300, 30),
              {**deal("SFO|1 week", 100, 90), "deal": False}]
        got = A.pick_alerts(ev, {}, self.today, 40)
        self.assertEqual([(f["key"], f["price"]) for f in got], [("LHR|1 week", 400)])

    def test_no_repeat_unless_cheaper(self):
        ev = [deal("LHR|1 week", 400, 45)]
        sent = A.mark_sent({}, ev, date(2026, 12, 18))
        self.assertEqual(A.pick_alerts(ev, sent, self.today, 40), [])
        self.assertEqual(A.pick_alerts([deal("LHR|1 week", 390, 46)], sent, self.today, 40), [])
        self.assertEqual(len(A.pick_alerts([deal("LHR|1 week", 370, 49)], sent, self.today, 40)), 1)
        old = A.mark_sent({}, ev, date(2026, 11, 1))
        self.assertEqual(len(A.pick_alerts(ev, old, self.today, 40)), 1)  # forgotten after 30 days

    def test_email_content(self):
        msg = A.build_email([deal("LHR|1 week", 400, 45, city="London <b>"), deal("FCO|1 week", 500, 41)],
                            "https://example.test/", "YHZ")
        self.assertEqual(msg["Subject"], "YHZ deal: London <b> $400 (45% off) + 1 more")
        body = msg.get_body(("html",)).get_content()
        self.assertIn("London &lt;b&gt;", body)
        self.assertIn("Nonstop", body)

    def test_send_skips_without_secrets(self):
        with mock.patch.dict(os.environ, {"ALERT_TO": "", "SMTP_USERNAME": "", "SMTP_PASSWORD": ""}):
            self.assertFalse(A.send(A.build_email([deal("LHR|1 week", 400, 45)], "u", "YHZ")))

    def test_send_uses_smtp(self):
        env = {"ALERT_TO": "a@example.test, b@example.test", "SMTP_USERNAME": "me@example.test", "SMTP_PASSWORD": "pw"}
        with mock.patch.dict(os.environ, env), mock.patch("smtplib.SMTP_SSL") as smtp:
            self.assertTrue(A.send(A.build_email([deal("LHR|1 week", 400, 45)], "u", "YHZ")))
            conn = smtp.return_value.__enter__.return_value
            conn.login.assert_called_once_with("me@example.test", "pw")
            sent = conn.send_message.call_args[0][0]
            self.assertEqual(sent["To"], "a@example.test, b@example.test")


    def test_push_skips_without_topic(self):
        with mock.patch.dict(os.environ, {"NTFY_TOPIC": ""}), mock.patch("urllib.request.urlopen") as u:
            self.assertFalse(A.send_push([deal("LHR|1 week", 400, 45)], "u"))
            u.assert_not_called()

    def test_push_posts_json(self):
        deals = [deal("LHR|1 week", 400, 45), deal("SFO|1 week", 398, 52)]
        with mock.patch.dict(os.environ, {"NTFY_TOPIC": "secret-topic"}), mock.patch("urllib.request.urlopen") as u:
            self.assertTrue(A.send_push(deals, "https://site/"))
            self.assertEqual(u.call_count, 2)
            req = u.call_args_list[0][0][0]
            body = json.loads(req.data)
            self.assertEqual(req.full_url, "https://ntfy.sh")
            self.assertEqual(body["topic"], "secret-topic")
            self.assertIn("45% off", body["title"])
            self.assertEqual([a["url"] for a in body["actions"]], ["https://site/#deal-lhr", "https://site/"])

    def test_push_summarises_extra_deals(self):
        deals = [deal(f"A{i}|1 week", 300 + i, 60) for i in range(7)]
        msgs = A.build_pushes(deals, "https://site/", "t")
        self.assertEqual(len(msgs), A.PUSH_MAX + 1)
        self.assertEqual(msgs[-1]["title"], "2 more deals from Halifax")
        self.assertIn("A5 $305", msgs[-1]["message"])


class TestAgeAndTrend(unittest.TestCase):
    def test_deal_age(self):
        ev = [deal("LHR|1 week", 400, 45), {**deal("YUL|1 week", 300, 10), "deal": False}]
        seen = D.track_deal_age(ev, {"LHR|1 week": "2026-12-17", "OLD|1 week": "2026-12-01"}, date(2026, 12, 20))
        self.assertEqual(seen, {"LHR|1 week": "2026-12-17"})
        self.assertEqual(ev[0]["days_listed"], 3)
        ev2 = [deal("FCO|1 week", 400, 45)]
        D.track_deal_age(ev2, {}, date(2026, 12, 20))
        self.assertEqual(ev2[0]["days_listed"], 0)

    def test_trend(self):
        ev = [deal("LHR|1 week", 400, 45)]
        h = {"routes": {"LHR|1 week": {"prices": {"2026-12-19": 700, "2026-12-18": 720, "2026-09-01": 900}}}}
        D.add_trends(ev, h, date(2026, 12, 20))
        self.assertEqual(ev[0]["trend"], [["2026-12-18", 720], ["2026-12-19", 700]])


if __name__ == "__main__":
    unittest.main()
