"""Unit tests for deal logic. Run: python -m unittest discover tests"""
import json
import unittest
from datetime import date, timedelta
from pathlib import Path

from yhzdeals import deals as D
from yhzdeals.scan import rotate_month, paced_budget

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
        self.assertEqual(out["LHR"]["deal_reason"], "40% under the usual $800")
        self.assertFalse(out["YYZ"]["deal"])  # no usual price yet
        self.assertIsNone(out["YYZ"]["pct_below"])

    def test_not_enough_history(self):
        fares = D.parse_explore(EXPLORE, self.search, CFG)
        history = {"routes": {}}
        D.update_history(history, [{**fares[0], "price": 900}], self.today - timedelta(days=1), 180)
        out = D.evaluate(fares, history, {}, self.today, CFG["deal_rules"])
        self.assertFalse(any(f["deal"] for f in out))

    def test_google_range_bottom_is_usual(self):
        fares = D.parse_explore(EXPLORE, self.search, CFG)
        ins = {"LHR|1 week": {"typical_low": 650, "typical_high": 1000, "checked": "2026-12-20"}}
        out = {f["dest"]: f for f in D.evaluate(fares, {"routes": {}}, ins, self.today, CFG["deal_rules"])}
        self.assertTrue(out["LHR"]["deal"])
        self.assertEqual(out["LHR"]["usual_price"], 650)  # bottom of the range, not the middle
        self.assertEqual(out["LHR"]["pct_below"], 26)
        ins = {"LHR|1 week": {"typical_low": 560, "typical_high": 1000}}
        out = {f["dest"]: f for f in D.evaluate(fares, {"routes": {}}, ins, self.today, CFG["deal_rules"])}
        self.assertFalse(out["LHR"]["deal"])  # $480 is only 14% under $560

    def test_google_price_history_beats_range(self):
        fares = D.parse_explore(EXPLORE, self.search, CFG)
        ins = {"LHR|1 week": {"typical_low": 400, "typical_high": 1000, "history_median": 700, "history_points": 60}}
        out = {f["dest"]: f for f in D.evaluate(fares, {"routes": {}}, ins, self.today, CFG["deal_rules"])}
        self.assertEqual(out["LHR"]["usual_price"], 700)
        self.assertEqual(out["LHR"]["pct_below"], 31)
        # 31% under usual, but $480 is not below Google's typical low of $400: not a deal
        self.assertFalse(out["LHR"]["deal"])

    def test_small_drop_is_not_a_deal(self):
        fares = D.parse_explore(EXPLORE, self.search, CFG)
        ins = {"LHR|1 week": {"typical_low": 500, "typical_high": 600}}
        out = {f["dest"]: f for f in D.evaluate(fares, {"routes": {}}, ins, self.today, CFG["deal_rules"])}
        self.assertEqual(out["LHR"]["pct_below"], 4)  # $480 vs the $500 bottom of the range
        self.assertFalse(out["LHR"]["deal"])

    def test_price_insights_parse(self):
        got = D.parse_price_insights({"price_insights": {"lowest_price": 500, "price_level": "low",
                                                         "typical_price_range": [600, 900],
                                                         "price_history": [[1, 700], [2, 800], [3, 750]]}})
        self.assertEqual(got["typical_low"], 600)
        self.assertEqual(got["history_median"], 750)
        self.assertEqual(got["history_points"], 3)
        self.assertIsNone(D.parse_price_insights({}))

    def test_pick_checks_prefers_cheap_per_km_and_skips_recent(self):
        fares = D.parse_explore(EXPLORE, self.search, CFG)
        picked = D.pick_price_checks(fares, {}, self.today, 1)
        self.assertEqual(picked[0]["dest"], "LHR")  # both nonstop; $480 for ~4600 km beats $310 for ~1300 km
        fares[0]["stops"] = 1
        self.assertEqual(D.pick_price_checks(fares, {}, self.today, 1)[0]["dest"], "YYZ")  # nonstop first
        fares[0]["stops"] = 0
        self.assertEqual(D.pick_price_checks(fares, {}, self.today, 0), [])
        recent = {"LHR|1 week": {"checked": "2026-12-19"}}
        self.assertEqual(D.pick_price_checks(fares, recent, self.today, 1)[0]["dest"], "YYZ")

    def test_cheapest_keeps_all_search_labels(self):
        a = D.parse_explore(EXPLORE, {"label": "Anywhere, 1 week", "travel_duration": 2}, CFG)
        b = D.parse_explore(EXPLORE, {"label": "Beaches, 1 week", "travel_duration": 2}, CFG)
        b[0]["price"] = 999
        out = {f["dest"]: f for f in D.cheapest_per_route(a + b)}
        self.assertEqual(out["LHR"]["price"], 480)
        self.assertEqual(out["LHR"]["found_in"], ["Anywhere, 1 week", "Beaches, 1 week"])

    def test_insight_not_shared_across_trip_lengths(self):
        wk = D.parse_explore(EXPLORE, {"label": "Anywhere, weekend", "travel_duration": 1}, CFG)
        ins = {"LHR|1 week": {"typical_low": 650, "typical_high": 1000}}
        out = {f["dest"]: f for f in D.evaluate(wk, {"routes": {}}, ins, self.today, CFG["deal_rules"])}
        self.assertEqual(out["LHR"]["key"], "LHR|weekend")
        self.assertFalse(out["LHR"]["deal"])  # a weekend fare isn't judged by a week-long trip's range
        self.assertIsNone(out["LHR"]["usual_price"])

    def test_paced_budget(self):
        today = date(2026, 12, 20)
        # plenty left: normal 7
        self.assertEqual(paced_budget({"total_searches_left": 203, "plan_renewal_date": "2027-01-20"}, today, 7)[0], 6)
        self.assertEqual(paced_budget({"total_searches_left": 250, "plan_renewal_date": "2027-01-20"}, today, 7)[0], 7)
        # nearly out: slows down, never negative
        self.assertEqual(paced_budget({"total_searches_left": 10, "plan_renewal_date": "2026-12-25"}, today, 7)[0], 2)
        self.assertEqual(paced_budget({"total_searches_left": 0, "plan_renewal_date": "2026-12-25"}, today, 7)[0], 0)
        # no renewal date: calendar month
        self.assertEqual(paced_budget({"plan_searches_left": 24, "plan_renewal_date": None}, today, 7)[0], 2)
        self.assertEqual(paced_budget({}, today, 7)[0], 7)

    def test_other_dates_respect_google_low(self):
        f = {"dest": "SFO", "depart": "2027-01-24", "usual_price": 969}
        cal = {"prices": [{"depart": "2027-01-25", "return": "2027-02-01", "price": 560},
                          {"depart": "2027-01-26", "return": "2027-02-02", "price": 600}]}
        got = D.other_dates(f, cal, 0.2, self.today, "YHZ", "CAD", google_low=570)
        self.assertEqual([d["price"] for d in got], [560])  # $600 is 38% under usual but above Google's low

    def test_plan_period_key(self):
        from yhzdeals.scan import plan_period_key
        self.assertEqual(plan_period_key(date(2026, 12, 20), 20), "2026-12")
        self.assertEqual(plan_period_key(date(2027, 1, 19), 20), "2026-12")
        self.assertEqual(plan_period_key(date(2027, 1, 20), 20), "2027-01")
        self.assertEqual(plan_period_key(date(2027, 3, 5), 1), "2027-03")

    def test_bag_info(self):
        self.assertEqual(D.bag_info("Flair Airlines", -79), {"personal": True, "carry_on": False, "checked": False})
        self.assertEqual(D.bag_info("WestJet", -0.4)["carry_on"], True)        # London
        self.assertEqual(D.bag_info("Air Canada", -86)["carry_on"], False)     # Cancun
        self.assertEqual(D.bag_info("Air Canada and Porter Airlines", -0.4)["carry_on"], True)
        self.assertEqual(D.bag_info("Air Canada and Flair Airlines", -0.4)["carry_on"], False)
        self.assertIsNone(D.bag_info("United and WestJet", -70)["carry_on"])  # unknown airline
        self.assertIsNone(D.bag_info("", -70)["personal"])

    def test_other_dates(self):
        fares = D.parse_explore(EXPLORE, self.search, CFG)
        ins = {"LHR|1 week": {"typical_low": 650, "typical_high": 1000}}
        cal = {"LHR|7": {"checked": "2026-12-20", "prices": D.parse_calendar({"prices": [
            {"outbound_date": "2027-02-10", "return_date": "2027-02-17", "price": 480},   # the deal itself
            {"outbound_date": "2027-02-12", "return_date": "2027-02-19", "price": 480},
            {"outbound_date": "2027-02-14", "return_date": "2027-02-21", "price": 520},   # 20% under 650: still a deal
            {"outbound_date": "2027-02-15", "return_date": "2027-02-22", "price": 540},   # 17% under: not
            {"outbound_date": "2026-12-19", "return_date": "2026-12-26", "price": 300},   # in the past
        ]})}}
        out = {f["dest"]: f for f in D.evaluate(fares, {"routes": {}}, ins, self.today, CFG["deal_rules"], cal)}
        got = [(d["depart"], d["price"]) for d in out["LHR"]["other_dates"]]
        self.assertEqual(got, [("2027-02-12", 480), ("2027-02-14", 520)])
        self.assertIn("2027-02-12", out["LHR"]["other_dates"][0]["google_flights_url"])
        self.assertEqual(out["YYZ"]["other_dates"], [])

    def test_cheaper_other_date_becomes_headline(self):
        fares = D.parse_explore(EXPLORE, self.search, CFG)
        ins = {"LHR|1 week": {"typical_low": 650, "typical_high": 1000}}
        cal = {"LHR|7": {"checked": "2026-12-20", "prices": [
            {"depart": "2027-02-20", "return": "2027-02-27", "price": 400},
            {"depart": "2027-02-18", "return": "2027-02-25", "price": 400},
            {"depart": "2027-02-12", "return": "2027-02-19", "price": 600}]}}
        out = {f["dest"]: f for f in D.evaluate(fares, {"routes": {}}, ins, self.today, CFG["deal_rules"], cal)}
        lhr = out["LHR"]
        self.assertEqual((lhr["depart"], lhr["price"], lhr["pct_below"]), ("2027-02-18", 400, 38))
        self.assertTrue(lhr["details_from_other_dates"])
        self.assertEqual([(d["depart"], d["price"]) for d in lhr["other_dates"]],
                         [("2027-02-20", 400), ("2027-02-10", 480)])  # $600 isn't 20% under $650
        self.assertIn("2027-02-18", lhr["google_flights_url"])

    def test_pick_date_checks_and_window(self):
        fares = D.parse_explore(EXPLORE, self.search, CFG)
        ins = {"LHR|1 week": {"typical_low": 650, "typical_high": 1000}}
        ev = D.evaluate(fares, {"routes": {}}, ins, self.today, CFG["deal_rules"])
        self.assertEqual([D.date_key(f) for f in D.pick_date_checks(ev, {}, self.today, 2)], ["LHR|7"])
        self.assertEqual(D.pick_date_checks(ev, {"LHR|7": {"checked": "2026-12-19"}}, self.today, 2), [])
        self.assertEqual(len(D.pick_date_checks(ev, {"LHR|7": {"checked": "2026-12-10"}}, self.today, 2)), 1)
        self.assertEqual(D.calendar_window(ev[0], self.today), ("2026-12-30", "2027-03-24"))
        near = {**ev[0], "depart": "2026-12-25"}
        self.assertEqual(D.calendar_window(near, self.today)[0], "2026-12-21")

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

    def _fare(self, price=500, **kw):
        f = D.parse_explore(EXPLORE, self.search, CFG)[0]
        return {**f, "price": price, **kw}

    def test_long_sale_stays_a_deal(self):
        """A sale that lasts longer than history_min_days must not become 'the usual price'."""
        f, ins = self._fare(500), {"LHR|1 week": {"history_median": 900, "history_points": 61}}
        history = {"routes": {}}
        for i in range(10):
            day = self.today + timedelta(days=i)
            D.update_history(history, [f], day, 180)
            out = D.evaluate([f], history, ins, day, CFG["deal_rules"])[0]
            self.assertTrue(out["deal"], f"stopped being a deal on day {i + 1}")
        # ... but after a month at that price, it is simply what the route costs.
        for i in range(10, 32):
            D.update_history(history, [f], self.today + timedelta(days=i), 180)
        self.assertFalse(D.evaluate([f], history, ins, self.today + timedelta(days=32), CFG["deal_rules"])[0]["deal"])

    def test_old_grid_does_not_set_headline(self):
        f, ins = self._fare(500), {"LHR|1 week": {"history_median": 900, "history_points": 61}}
        grid = {"prices": [{"depart": "2027-02-12", "return": "2027-02-19", "price": 450}]}
        for checked, price in ((self.today, 450), (self.today - timedelta(days=1), 500)):
            dates = {"LHR|7": {**grid, "checked": checked.isoformat()}}
            out = D.evaluate([f], {}, ins, self.today, CFG["deal_rules"], dates)[0]
            self.assertEqual(out["price"], price)
            self.assertEqual(out["dates_checked"], checked.isoformat())
            self.assertEqual(out["calendar"], [["2027-02-12", 450]])
        # and that old, cheaper grid is worth checking again before the usual 3 days are up
        self.assertEqual(len(D.pick_date_checks([out], dates, self.today, 2)), 1)

    def test_departed_fares_dropped(self):
        self.assertEqual(D.evaluate([self._fare()], {}, {}, date(2027, 2, 10), CFG["deal_rules"]), [])

    def test_deal_without_google_history_checked_first(self):
        fares = D.parse_explore(EXPLORE, self.search, CFG)
        ins = {"LHR|1 week": {"checked": self.today.isoformat(), "history_median": 900}}
        pick = lambda **kw: [f["dest"] for f in D.pick_price_checks(fares, ins, self.today, 1, **kw)]
        self.assertEqual(pick(), ["YYZ"])
        self.assertEqual(pick(deal_keys={"LHR|1 week"}), ["LHR"])
        ins["LHR|1 week"]["history"] = []
        self.assertEqual(pick(deal_keys={"LHR|1 week"}), ["YYZ"])

    def test_google_history_kept_and_charted(self):
        ins = D.parse_price_insights({"price_insights": {"price_history": [[1797206400, 900], [1797292800, 880]]}})
        self.assertEqual(ins["history"], [["2026-12-14", 900], ["2026-12-15", 880]])
        f = {"key": "LHR|1 week", "deal": True}
        history = {"routes": {"LHR|1 week": {"prices": {"2026-12-15": 500, "2026-12-16": 510}}}}
        D.add_trends([f], history, self.today, insights={"LHR|1 week": ins})
        self.assertEqual(f["trend"], [["2026-12-14", 900], ["2026-12-15", 500], ["2026-12-16", 510]])


if __name__ == "__main__":
    unittest.main()
