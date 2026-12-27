"""R106-style fictional original receipt, offline only."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import hashlib
import importlib.util
import json
import unittest

from lztcore import manual_public as mp, receipt_handoff as handoff
from test_round109_single_document_routes import LocalFixture, expected, lines, pdf, CODE


@unittest.skipUnless(all(importlib.util.find_spec(n) for n in ("reportlab", "pypdf")),
                     "optional PDF dependencies unavailable")
class ReceiptTests(LocalFixture):
    def setUp(self):
        super().setUp()
        self.project = self.case()
        route = "sse_disciplinary_pdf"
        e = expected(route)
        approval = self.grant(self.project, route)
        key = mp.prepare(self.project, "M01", e, approval_id=approval, confirm=True)["binding_id"]
        self.receipt = self.root / "receipt.json"
        self.pdf = self.root / "sample.pdf"
        pdf(self.pdf, lines(route))
        raw = self.pdf.read_bytes()
        self.data = dict(captcha_solved=False, status=200, sha256=hashlib.sha256(raw).hexdigest(),
                         retry=False, state="ORIGINAL_PUBLIC_PDF_RECEIVED", bytes=len(raw),
                         query_submitted=False, content_type="application/pdf", credential_login=False,
                         entry=e["official_url"], full_site_coverage=False, legal_conclusion=None,
                         observed_at="2025-10-11T11:00:00.1234567Z")
        self.args = [str(self.project), key, str(self.receipt), str(self.pdf)]
        self.change()

    def change(self, **kw):
        self.receipt.write_text(json.dumps(dict(self.data, **kw)), encoding="utf8")

    def cli(self, status, *args):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(handoff.main(self.args + list(args)), status, err.getvalue())
        if status:
            self.assertEqual(out.getvalue(), "")
            self.assertNotIn(str(self.root), err.getvalue())
            return err.getvalue().strip()
        return json.loads(out.getvalue())

    def test_strict_receipt(self):
        for delta in (dict(status=403), dict(credential_login=True), dict(captcha_solved=True),
                      dict(entry=self.data["entry"] + "?x"), dict(sha256="0"*64),
                      dict(bytes=True), dict(observed_at="2099-12-12T00:00:00Z"),
                      dict(observed_at="2025-09-28T00:00:00Z"), dict(full_site_coverage=True), dict(extra="unexpected")):
            with self.subTest(delta=delta):
                self.change(**delta)
                self.cli(3, "--preview")
        self.receipt.write_text("{}", encoding="utf8")
        self.cli(3, "--preview")
        self.receipt.write_text("{", encoding="utf8")
        self.cli(2, "--preview")

    def test_review_replays_and_pins(self):
        self.cli(3)
        self.cli(3, "--preview", "--confirm")
        d = self.cli(0, "--preview")
        self.assertEqual(d["identity"], "UNKNOWN")
        self.assertEqual(d["captured_at"], "2025-10-11T11:00:00.123456Z")
        self.assertNotIn(CODE, json.dumps(d))
        self.assertIsNone(d["review_template"]["prior_review"])
        self.assertEqual(d["review_template"]["entity_identifier"], "")
        review = dict(fingerprint=d["fingerprint"], entity_identifier=CODE,
                      prior_review=True, prior_reason="Fictional fixture")
        mp.write_new(self.project / "review.json", review)
        args = ["--review", "review.json", "--confirm", "--allow-missing-embedded-uscc"]
        self.cli(3, "--review", "review.json")
        self.change(observed_at="2025-10-11T11:00:00Z")
        self.assertEqual(self.cli(3, *args), "REVIEW_PREVIEW_AGAIN")
        self.change()
        mp.write_new(self.project / "old.json", dict(review, prior_review=False, prior_reason=""))
        self.assertEqual(self.cli(3, "--review", "old.json", "--confirm"), "OLD_SOURCE_REQUIRES_PRIOR_REVIEW")
        result = self.cli(0, *args)
        self.assertFalse(result["official_evidence_registered"])
        self.assertEqual(result["state"], "PENDING_HUMAN_REVIEW")
        self.assertIn(mp.MISSING_IDENTIFIER_FLAG, result["flags"])
        self.assertEqual(self.cli(3, *args), "DUPLICATE_SOURCE_BYTES")
        self.pdf.write_bytes(self.pdf.read_bytes() + b"\n")
        self.assertEqual(self.cli(3, *args), "RECEIPT_PDF_MISMATCH")
