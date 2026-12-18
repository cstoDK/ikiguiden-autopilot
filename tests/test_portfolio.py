"""Regressioner i porteføljens målinger. Ingen livekald."""
import io
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import insights as ig


class Portfolio(unittest.TestCase):
    def hent(self, profil="en", fejl=None):
        data = {"tragt": {
            "2026-12-17": {
                "hierarki_start|codex_qa_en": 1, "hierarki_koeb_klik|codex_qa_en": 1,
                "hierarki_start|codex_test_en": 4, "hierarki_start|claude_test_en": 2,
                "arketype_start|codex_qa": 7, "hierarki_start|google_en": 2,
                "arketype_start|instagram_dm": 3, "instagram_landing|instagram_bio": 4,
                "arketype_foerste_svar|instagram_dm": 2, "arketype_knap_synlig|google": 1,
                "hierarki_betalt|google_en": 1},
            "2026-12-18": {"hierarki_start|google_en": 30}},
            "koeb": {"2026-12-17": {"hierarki_en": 1, "arketype": 3}},
            "stripeFejl": fejl}
        medie = io.BytesIO(json.dumps(data).encode())
        with patch.object(ig.common, "PROFILE", profil), patch.object(ig.urllib.request, "urlopen", return_value=medie):
            return ig.fetch_sitetal(datetime(2026, 12, 18, 8, tzinfo=timezone.utc))[0]

    def test_engelsk(self):
        tal = self.hent()
        self.assertEqual(tal["seneste_7"]["hierarki_start"], {"google": 2, "i_alt": 2})
        self.assertNotIn("hierarki_koeb_klik", tal["seneste_7"])
        self.assertNotIn("arketype_start", tal["seneste_7"])
        rows = ig.salg_lines(tal)
        self.assertEqual(sum("Køb, hierarki_en" in row for row in rows), 1)
        self.assertIn("| Køb, hierarki_en (Stripe) | 1 (fra lancering) | ikke lanceret |", rows)
        self.assertIn("| hierarki_start | 2 (fra lancering) | ikke lanceret |", rows)
        self.assertIn("| hierarki_koeb_klik | 0 (fra lancering) | ikke lanceret |", rows)

    def test_dansk(self):
        tal = self.hent("")
        rows = ig.salg_lines(tal)
        self.assertFalse(any("hierarki" in row for row in rows))
        self.assertEqual(tal["seneste_7"]["arketype_start"]["i_alt"], 3)
        self.assertIn("| instagram_landing | 4 | ukendt | 4 |", ig.umami_lines(tal))
        self.assertIn("| arketype_foerste_svar | 2 | ukendt |", rows)
        self.assertIn("| arketype_knap_synlig | 1 | ukendt |", rows)
        self.assertIn("| Køb, arketype (Stripe) | 3 | 0 |", rows)

    def test_ukendt_salg(self):
        rows = ig.salg_lines(self.hent(fejl="netværk"))
        self.assertIn("| Køb (Stripe) | ukendt | ukendt |", rows)
        self.assertFalse(any("Køb, hierarki_en" in row for row in rows))


if __name__ == "__main__":
    unittest.main()
