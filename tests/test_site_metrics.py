"""Offline regression checks. Run python3 tests/test_site_metrics.py."""
import io
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import insights

NOW = datetime(2026, 12, 14, 6, tzinfo=timezone.utc)
DATA = {
    "tragt": {
        "2026-11-29": {"arketype_start|google_en": 100},
        "2026-11-30": {"arketype_start|google_en": 2},
        "2026-12-07": {"arketype_start|google_en": 1, "arketype_start|google": 5},
        "2026-12-13": {"arketype_faerdig|instagram_dm_en": 1, "work_view|google_en": 3,
                       "work_start|codex_test_en": 1, "arketype_start|claude_test": 2,
                       "work_finish|google_en": 1, "work_next|google_en": 1},
        "2026-12-14": {"arketype_start|google_en": 100}
    },
    "koeb": {"2026-12-13": {"arketype_en": 1, "arketype": 2}},
    "stripeFejl": None,
}


class SiteMetrics(unittest.TestCase):
    def read(self, profile, data=DATA):
        with patch.object(insights.common, "PROFILE", profile), patch.object(
            insights.urllib.request, "urlopen", return_value=io.BytesIO(json.dumps(data).encode())
        ) as fetch:
            result, errors = insights.fetch_sitetal(NOW)
            self.assertTrue(fetch.call_args.args[0].full_url.endswith("?dage=15"))
            return result, errors, insights.summarize([], errors, NOW.isoformat(), result, None, NOW)

    def test_en(self):
        r, errors, md = self.read("en")
        self.assertFalse(errors)
        self.assertEqual(r["forrige_7"]["arketype_start"]["i_alt"], 2)
        self.assertEqual(r["seneste_7"]["arketype_start"]["i_alt"], 1)
        self.assertNotIn("work_start", r["seneste_7"])
        self.assertIn("| arketype_faerdig | 1 | 0 | 1 |", md)
        self.assertIn("| work_finish | 1 | 0 |", md)
        self.assertIn("| Køb, arketype_en (Stripe) | 1 | 0 |", md)
        self.assertNotIn("Køb, arketype (Stripe)", md)
        self.assertIn("| arketype | 0 |  | 0 | 1 |", md)

    def test_da(self):
        r, _, md = self.read("")
        self.assertEqual(r["seneste_7"]["arketype_start"]["i_alt"], 5)
        self.assertIn("| Køb, arketype (Stripe) | 2 | 0 |", md)
        self.assertNotIn("arketype_en", md)
        self.assertNotIn("work_finish", md)

    def test_errors(self):
        for bad in [{}, dict(DATA, tragtFejl=True)]:
            with self.assertRaises(ValueError):
                self.read("en", bad)
        for bad in [dict(DATA, stripeFejl="offline"), dict(DATA, koeb=None)]:
            r, errors, md = self.read("en", bad)
            self.assertTrue(errors)
            self.assertIn("ukendt | ukendt", md)
            self.assertEqual(r["koeb"]["seneste_7"], {})

    def test_discovery(self):
        data = dict(DATA, tragt={
            "2026-12-14": {"five_view|google_en": 99},
            "2026-12-15": {"five_view|google_en": 5, "five_view|codex_test_en": 8,
                           "pair_finish|friend_share_en": 1, "five_view|instagram_bio_en": 2,
                           "five_view|tiktok_bio_en": 3, "five_view|direkte_en": 4}
        })
        with patch.object(insights.common, "PROFILE", "en"), patch.object(
            insights.urllib.request, "urlopen", return_value=io.BytesIO(json.dumps(data).encode())
        ):
            r, _ = insights.fetch_sitetal(datetime(2026, 12, 17, tzinfo=timezone.utc))
        md = "\n".join(insights.salg_lines(r))
        self.assertIn("| five_view | 14 (2 dage) | ikke lanceret |", md)
        self.assertIn("| five_view | 5 | 2 | 3 | 0 | 4 |", md)
        self.assertIn("| pair_finish | 0 | 0 | 0 | 1 | 0 |", md)
        self.assertNotIn("five_view", self.read("")[2])

    def test_calendar(self):
        rows = [{"tidspunkt": t, "vinkel": "arketype", "views": 10} for t in
                ("2026-12-06T22:59:00Z", "2026-12-06T23:00:00Z", "2026-12-13T23:00:00Z")]
        self.assertIn("| arketype | 1 | 10 |", "\n".join(insights.vinkel_lines(rows, None, {}, NOW)))


if __name__ == "__main__":
    unittest.main()
