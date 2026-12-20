"""Unit tests for deal logic. Run: python -m unittest discover tests"""
import json
import unittest
from datetime import date, timedelta
from pathlib import Path

from yhzdeals import deals as D
from yhzdeals.scan import rotate_month

CFG = json.loads((Path(__file__).resolve().parent.parent / "config.json").read_text())

# Synthetic SerpApi-shaped response (made-up values, for tests only).
EXPLORE = {
    "destinations": [
        {"name": "London", "country": "United Kingdom",
         "gps_coordinates": {"latitude": 51.47, "longitude": -0.45},
         "destination_airport": {"code": "LHR"}, "start_date": "2027-02-10", "end_date": "2027-02-17",
         "flight_price": 480, "flight_duration": 395, "number_of_stops": 0, "airline": "Air Canada"},
        {"name": "Toronto", "country": "Canada",
         "gps_coordinates": {"latitude": 43.68, "longitude": -79.63},
         "destination_airport": {"code": "YYZ"}, "start_date": "2027-01-15", "end_date": "2027-01-22",
         "flight_price": 310, "number_of_stops": 0, "airline": "WestJet"},
        {"name": "No price", "destination_airport": {"code": "XXX"}},
    ]
}


class TestDeals(unittest.TestCase):
    def setUp(self):
        self.search = {"label": "Anywhere, 1 week", "travel_duration": 2}
        self.today = date(2026, 12, 20)

    def test_parse(self):
        fares = D.parse_explore(EXPLORE, self.search, CFG)
        self.assertEqual([f["dest"] for f in fares], ["LHR", "YYZ"])
        lhr = fares[0]
        self.assertEqual(lhr["key"], "LHR|1 week")
        self.assertEqual(lhr["nights"], 7)
        self.assertTrue(4500 < lhr["distance_km"] < 4800)
        self.assertIn("google.com/travel/flights", lhr["google_flights_url"])

    def test_history_deal(self):
        fares = D.parse_explore(EXPLORE, self.search, CFG)
        history = {"routes": {}}
        # 10 days of normal LHR prices around $800
        for i in range(1, 11):
            day = self.today - timedelta(days=i)
            D.update_history(history, [{**fares[0], "price": 800}], day, 180)
        D.update_history(history, fares, self.today, 180)
        out = {f["dest"]: f for f in D.evaluate(fares, history, {}, self.today, CFG["deal_rules"])}
        self.assertTrue(out["LHR"]["deal"])
        self.assertEqual(out["LHR"]["pct_below"], 40)
        self.assertEqual(out["LHR"]["usual_price"], 800)
        self.assertFalse(out["YYZ"]["deal"])  # no history yet

    def test_not_enough_history(self):
        fares = D.parse_explore(EXPLORE, self.search, CFG)
        history = {"routes": {}}
        D.update_history(history, [{**fares[0], "price": 900}], self.today - timedelta(days=1), 180)
        out = D.evaluate(fares, history, {}, self.today, CFG["deal_rules"])
        self.assertFalse(any(f["deal"] for f in out))

    def test_google_insight_deal(self):
        fares = D.parse_explore(EXPLORE, self.search, CFG)
        ins = {"LHR|1 week": {"typical_low": 650, "typical_high": 1000, "price_level": "low",
                              "checked": "2026-12-20", "depart": "2027-02-10", "return": "2027-02-17"}}
        out = {f["dest"]: f for f in D.evaluate(fares, {"routes": {}}, ins, self.today, CFG["deal_rules"])}
        self.assertTrue(out["LHR"]["deal"])
        self.assertIn("typical", out["LHR"]["deal_reason"])
        self.assertEqual(out["LHR"]["usual_price"], 650)
        self.assertEqual(out["LHR"]["pct_below"], 26)

    def test_price_insights_parse(self):
        got = D.parse_price_insights({"price_insights": {"lowest_price": 500, "price_level": "low",
                                                         "typical_price_range": [600, 900]}})
        self.assertEqual(got["typical_low"], 600)
        self.assertIsNone(D.parse_price_insights({}))

    def test_pick_checks_prefers_cheap_per_km_and_skips_recent(self):
        fares = D.parse_explore(EXPLORE, self.search, CFG)
        picked = D.pick_price_checks(fares, {}, self.today, 1)
        self.assertEqual(picked[0]["dest"], "LHR")  # $480 for ~4600 km beats $310 for ~1300 km
        recent = {"LHR|1 week": {"checked": "2026-12-19"}}
        self.assertEqual(D.pick_price_checks(fares, recent, self.today, 1)[0]["dest"], "YYZ")

    def test_cheapest_keeps_all_search_labels(self):
        a = D.parse_explore(EXPLORE, {"label": "Anywhere, 1 week", "travel_duration": 2}, CFG)
        b = D.parse_explore(EXPLORE, {"label": "Beaches, 1 week", "travel_duration": 2}, CFG)
        b[0]["price"] = 999
        out = {f["dest"]: f for f in D.cheapest_per_route(a + b)}
        self.assertEqual(out["LHR"]["price"], 480)
        self.assertEqual(out["LHR"]["found_in"], ["Anywhere, 1 week", "Beaches, 1 week"])

    def test_history_pruned(self):
        h = {"routes": {"A|1 week": {"city": "A", "country": "", "prices": {"2020-01-01": 1}}}}
        D.update_history(h, [], self.today, 180)
        self.assertEqual(h["routes"]["A|1 week"]["prices"], {})

    def test_rotate_month_within_six(self):
        for i in range(12):
            d = self.today + timedelta(days=i)
            m = rotate_month(d)
            ahead = (m - d.month) % 12
            self.assertTrue(0 <= ahead < 6)


if __name__ == "__main__":
    unittest.main()
