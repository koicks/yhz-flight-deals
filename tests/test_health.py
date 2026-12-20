import os
import unittest
from datetime import datetime, timezone
from unittest import mock

from yhzdeals import health as H

NOW = datetime(2026, 12, 20, 16, 0, tzinfo=timezone.utc)


class TestHealth(unittest.TestCase):
    def test_fresh_and_clean(self):
        self.assertEqual(H.problems({"updated": "2026-12-20T11:20+00:00", "errors": []}, NOW), [])

    def test_stale(self):
        p = H.problems({"updated": "2026-12-17T11:20+00:00", "errors": []}, NOW)
        self.assertEqual(len(p), 1)
        self.assertIn("Dec 17", p[0])

    def test_errors_and_missing(self):
        self.assertEqual(len(H.problems({"updated": "2026-12-20T11:20+00:00", "errors": ["x: HTTP 500"]}, NOW)), 1)
        self.assertEqual(len(H.problems({}, NOW)), 1)

    def test_push_needs_topic(self):
        with mock.patch.dict(os.environ, {"NTFY_TOPIC": ""}), mock.patch("urllib.request.urlopen") as u:
            self.assertFalse(H.push("t", "m"))
            u.assert_not_called()
        with mock.patch.dict(os.environ, {"NTFY_TOPIC": "abc"}), mock.patch("urllib.request.urlopen") as u:
            self.assertTrue(H.push("t", "m", "https://x"))
            u.assert_called_once()

    def test_main_runs_without_topic(self):
        with mock.patch.dict(os.environ, {"NTFY_TOPIC": ""}):
            self.assertEqual(H.main([]), 0)
            self.assertEqual(H.main(["--scan-failed"]), 0)


if __name__ == "__main__":
    unittest.main()
