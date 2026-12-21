"""End-to-end scan with a fake SerpApi: no network, files written to a temp folder."""
import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from yhzdeals import scan, serpapi

ROOT = Path(__file__).resolve().parent.parent


def explore_reply(n=6):
    return {"destinations": [
        {"name": f"City {i}", "country": "Canada", "gps_coordinates": {"latitude": 45, "longitude": -70 - i},
         "destination_airport": {"code": f"C{i:02}"}, "start_date": "2027-02-10", "end_date": "2027-02-17",
         "flight_price": 300 + i, "number_of_stops": 0, "airline": "WestJet"} for i in range(n)]}


class TestScan(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        shutil.copy(ROOT / "config.json", self.root / "config.json")
        for name, value in (("ROOT", self.root), ("DATA", self.root / "data"), ("SITE_DATA", self.root / "docs/data")):
            p = mock.patch.object(scan, name, value)
            p.start()
            self.addCleanup(p.stop)

    def run_scan(self, *args, search=None, left=70, day="2026-12-22"):
        self.calls = []

        def fake(params, key, **kw):
            self.calls.append(params["engine"])
            return search(params) if search else {}

        with mock.patch.object(serpapi, "search", fake), mock.patch.dict("os.environ", {"SERPAPI_KEY": "k"}), \
                mock.patch.object(serpapi, "account", return_value={"total_searches_left": left,
                                                                    "plan_renewal_date": "2027-01-01"}), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(scan.main(["--today", day, *args]), 0)
        return json.loads((self.root / "docs/data/deals.json").read_text())

    @staticmethod
    def reply(params):
        if params["engine"] == "google_travel_explore":
            return explore_reply()
        if params["engine"] == "google_flights":
            return {"price_insights": {"typical_price_range": [500, 900], "price_history": [[1797206400 + i * 86400, 600] for i in range(10)]}}
        return {"prices": [{"outbound_date": "2027-02-12", "return_date": "2027-02-19", "price": 250}]}

    def test_uses_whole_daily_share_and_never_more(self):
        page = self.run_scan(search=self.reply)  # 70 left over 10 days: 7 today
        self.assertEqual(len(self.calls), 7)
        self.assertEqual(page["searches_used_this_month"], 7)
        self.assertEqual([self.calls.count(e) for e in ("google_travel_explore", "google_flights", "google_flights_calendar")], [4, 2, 1])
        best = page["fares"][0]
        self.assertTrue(best["deal"])
        self.assertEqual(best["price"], 250)  # the date grid's cheaper date, checked today

    def test_tight_budget(self):
        self.run_scan(search=self.reply, left=20)
        self.assertEqual(len(self.calls), 2)

    def test_empty_price_check_not_repeated(self):
        empty = lambda p: explore_reply(1) if p["engine"] == "google_travel_explore" else {}
        self.run_scan(search=empty)
        self.assertEqual(self.calls.count("google_flights"), 1)
        self.run_scan(search=empty, day="2026-12-23")
        self.assertEqual(self.calls.count("google_flights"), 0)

    def test_rebuild_keeps_update_time(self):
        first = self.run_scan(search=self.reply)
        path = self.root / "docs/data/deals.json"
        path.write_text(json.dumps({**first, "updated": "2026-12-22T10:43+00:00"}))
        again = self.run_scan("--rebuild", day="2026-12-23")
        self.assertEqual(self.calls, [])
        self.assertEqual((again["updated"], again["scan_date"]), ("2026-12-22T10:43+00:00", "2026-12-22"))


class TestSerpApi(unittest.TestCase):
    def test_garbled_reply_is_a_serpapi_error(self):
        reply = mock.MagicMock()
        reply.__enter__.return_value.read.return_value = b"<html>cut off"
        with mock.patch("urllib.request.urlopen", return_value=reply), mock.patch("time.sleep"):
            with self.assertRaises(serpapi.SerpApiError):
                serpapi.search({"engine": "x"}, "k")

    def test_key_never_in_error(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("failed: api_key=SECRET123")), mock.patch("time.sleep"):
            with self.assertRaises(serpapi.SerpApiError) as e:
                serpapi.search({"engine": "x"}, "SECRET123")
        self.assertNotIn("SECRET123", str(e.exception))


if __name__ == "__main__":
    unittest.main()
