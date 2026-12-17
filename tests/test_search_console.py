"""Test af Search Console-hentningen uden netværk. Kør: python3 tests/test_search_console.py"""
import base64
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import search_console as sc  # noqa: E402


class TestSearchConsole(unittest.TestCase):
    def test_perioder_springer_de_seneste_dage_over(self):
        nu, foer = sc.perioder(date(2026, 12, 15))
        self.assertEqual((nu[0], nu[1]), (date(2026, 12, 6), date(2026, 12, 12)))
        self.assertEqual((foer[0], foer[1]), (date(2026, 11, 29), date(2026, 12, 5)))

    def test_fejltekst_viser_googles_begrundelse(self):
        import io
        import urllib.error
        krop = json.dumps({"error": {"code": 403, "status": "PERMISSION_DENIED",
                                     "message": "Search Console API has not been used in project 1 before or it is disabled.",
                                     "details": [{"reason": "SERVICE_DISABLED"}]}}).encode()
        e = urllib.error.HTTPError("https://x", 403, "Forbidden", {}, io.BytesIO(krop))
        tekst = sc.fejltekst(e)
        self.assertIn("HTTP 403", tekst)
        self.assertIn("PERMISSION_DENIED", tekst)
        self.assertIn("SERVICE_DISABLED", tekst)
        self.assertIn("has not been used", tekst)
        tom = urllib.error.HTTPError("https://x", 500, "Fejl", {}, io.BytesIO(b"ikke json"))
        self.assertEqual(sc.fejltekst(tom), "HTTP 500")
        self.assertEqual(sc.fejltekst(TimeoutError()), "TimeoutError")

    def test_sti_af(self):
        self.assertEqual(sc.sti_af("https://ikigaiguide.dk/"), "/")
        self.assertEqual(sc.sti_af("https://ikigaiguide.dk/en/archetypes/test?koen=mand"), "/en/archetypes/test?koen=mand")

    def test_mangler_hemmelighed_skriver_intet(self):
        with patch.dict(os.environ, {"GSC_SERVICE_ACCOUNT_JSON": ""}), patch.object(sc, "RESULTS", Path(tempfile.mkdtemp()) / "r"):
            self.assertEqual(sc.main(), 0)
            self.assertFalse((sc.RESULTS / "SOEGNING.md").exists())

    def test_jwt_signeres_med_servicekontoens_noegle(self):
        d = Path(tempfile.mkdtemp())
        subprocess.run(["openssl", "genrsa", "-out", str(d / "k.pem"), "2048"], check=True, capture_output=True)
        subprocess.run(["openssl", "rsa", "-in", str(d / "k.pem"), "-pubout", "-out", str(d / "pub.pem")], check=True, capture_output=True)
        konto = {"client_email": "x@y.iam.gserviceaccount.com", "token_uri": "https://oauth2.googleapis.com/token",
                 "private_key": (d / "k.pem").read_text()}
        fanget = {}

        class Svar:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b'{"access_token": "abc"}'

        def falsk_urlopen(req, timeout=0):
            fanget["data"] = req.data
            return Svar()

        with patch.object(sc.urllib.request, "urlopen", falsk_urlopen), patch.object(sc.json, "load", lambda r: json.loads(r.read())):
            self.assertEqual(sc.adgangsnoegle(konto), "abc")
        jwt = dict(p.split("=", 1) for p in fanget["data"].decode().split("&"))["assertion"]
        hoved, krav, sig = jwt.split(".")
        pad = lambda s: s + "=" * (-len(s) % 4)  # noqa: E731
        self.assertEqual(json.loads(base64.urlsafe_b64decode(pad(krav)))["scope"], sc.SCOPE)
        (d / "sig").write_bytes(base64.urlsafe_b64decode(pad(sig)))
        ok = subprocess.run(["openssl", "dgst", "-sha256", "-verify", str(d / "pub.pem"), "-signature", str(d / "sig")],
                            input=f"{hoved}.{krav}".encode(), capture_output=True)
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)

    def test_oversigt(self):
        data = {"hentet": "2026-12-15T10:00+00:00", "periode": ["2026-12-06", "2026-12-12"],
                "forrige_periode": ["2026-11-29", "2026-12-05"],
                "total": {"klik": 9, "eksponeringer": 1451, "ctr": 0.6, "placering": 13.3},
                "forrige_total": {"klik": 8, "eksponeringer": 398, "ctr": 2.0, "placering": 14.1},
                "forespoergsler": [{"query": "ikigai test", "klik": 2, "eksponeringer": 4, "ctr": 50.0, "placering": 2.2}],
                "sider": [], "lande": [],
                "indeks": [{"sti": "/", "dom": "PASS", "daekning": "Submitted and indexed", "sidst_crawlet": ""},
                           {"sti": "/om", "dom": "NEUTRAL", "daekning": "Discovered - currently not indexed", "sidst_crawlet": ""}],
                "fejl": []}
        md = sc.oversigt(data)
        self.assertIn("| Eksponeringer | 1.451 | 398 |", md)
        self.assertIn("| Gns. placering | 13,3 | 14,1 |", md)
        self.assertIn("| Forespørgsel | Klik | Eksponeringer | Placering |", md)
        self.assertIn("1 af 2 adresser i sitemap er indekseret.", md)
        self.assertIn("- /om (Discovered - currently not indexed)", md)
        self.assertNotIn("—", md)
        self.assertNotIn("–", md)


if __name__ == "__main__":
    unittest.main()
