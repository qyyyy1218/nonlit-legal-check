"""Conflicting signature dates must suppress the whole preview, not select the last valid date."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

from lztcore import source_profiles as sp
from test_round109_single_document_routes import ROUTES, lines, pdf, expected


@unittest.skipUnless(all(importlib.util.find_spec(m) for m in ("reportlab", "pypdf")),
                     "PDF test dependencies missing")
class SignatureDates(unittest.TestCase):
    def test_conflicting_signatures(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fictional.pdf"
            for route, spec in ROUTES.items():
                signer = lines(route)[-2]
                for other in ("2025-09-30", "2025/09/30", "2025年2月29日", "2025年9月30日"):
                    with self.subTest(route=route, other=other):
                        pdf(path, lines(route, extra=(signer, other)))
                        result = sp.extract(path, spec[-1], expected(route)["official_url"], confirmed=True)
                        self.assertEqual(result["physical_pages"], 1)
                        self.assertEqual(result["fields"], {k: {"reason": sp.REASON} for k in sp.FIELDS})

    def test_unsigned_reference_does_not_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fictional.pdf"
            for route, spec in ROUTES.items():
                with self.subTest(route=route):
                    pdf(path, lines(route, extra=("2025-09-30",)))
                    fields = sp.extract(path, spec[-1], expected(route)["official_url"], confirmed=True)["fields"]
                    self.assertEqual(fields["decision_date"]["value"], "2025-10-01")
                    self.assertNotIn("value", fields["entity_identifier"])
