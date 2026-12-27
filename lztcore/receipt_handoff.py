"""Offline handoff for an explicitly selected R106-style original and receipt."""
import argparse
from datetime import timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys

from . import manual_public as mp, observed_draft as od, proof, source_profiles
from .manual_public import need


def preview(project, binding, receipt, pdf):
    place, _, info, expected_sha, _ = mp.load(project, binding)
    need("single_document_route" in info, "SINGLE_DOCUMENT_ROUTE_REQUIRED")
    need(receipt.suffix.lower() == ".json" and pdf.suffix.lower() == ".pdf",
         "SELECT_JSON_AND_PDF")
    record, receipt_sha = proof.read(receipt)
    mp.exact(record, "captcha_solved status sha256 retry state bytes query_submitted "
             "content_type credential_login entry full_site_coverage legal_conclusion observed_at")
    need(type(record["status"]) is int and record["status"] == 200
         and record["state"] == "ORIGINAL_PUBLIC_PDF_RECEIVED"
         and record["content_type"] == "application/pdf"
         and record["legal_conclusion"] is None
         and all(record[k] is False for k in ("captcha_solved", "retry", "query_submitted",
                                              "credential_login", "full_site_coverage")),
         "PUBLIC_ORIGINAL_RECEIPT_REQUIRED")
    url = record["entry"]
    need(url == info["official_url"], "RECEIPT_URL_MISMATCH")
    profile = mp.single_document_source_gate(info["single_document_route"],
                                             info["official_host"], url, info["category"])
    # R106 uses .NET UTC ticks (7 digits); intake accepts at most microseconds.
    raw_time = record["observed_at"]
    need(isinstance(raw_time, str), "TIMESTAMP")
    captured = re.sub(r"(\.[0-9]{6})[0-9]Z\Z", r"\1Z", raw_time)
    local_day = mp.ensure_time(captured).astimezone(timezone(timedelta(hours=8))).date()
    need(local_day.isoformat() >= info["decision_date"], "RECEIPT_BEFORE_DECISION")
    pin = od.selected_pin(pdf.absolute())
    need(type(record["bytes"]) is int and record["bytes"] == pin["bytes"]
         and record["sha256"] == pin["sha256"], "RECEIPT_PDF_MISMATCH")
    need(not Path(pin["path"]).resolve().is_relative_to(mp.folder(place).resolve()),
         "SOURCE_IS_ARCHIVED_CANDIDATE")
    data = source_profiles.extract(pin["path"], profile, url, confirmed=True)
    need(data["pin"] == pin, "DRAFT_SOURCE_CHANGED")
    fields = {}
    for key in ("name", "category", "document_no", "decision_date"):
        item = data["fields"][key]
        need("value" in item, "PROFILE_REVIEW_REQUIRED")
        need(item["value"] == info[key], "EXACT_MISMATCH_" + key.upper())
        fields[key] = item
    pages = data["physical_pages"]
    need(type(pages) is int and 1 <= pages <= od.MAX_DRAFT_PAGES, "PAGE_REVIEW")
    need(mp.load(place, binding)[3] == expected_sha, "STALE_REVIEW")
    od.verify_pin(pin)
    need(proof.read(receipt)[1] == receipt_sha, "RECEIPT_CHANGED")
    draft = dict(binding=binding, expected_sha256=expected_sha, receipt_sha256=receipt_sha,
                 pdf_sha256=pin["sha256"], fields=fields, pages=pages, official_url=url,
                 captured_at=captured, observed_at_raw=raw_time, identity="UNKNOWN",
                 state="DRAFT_ONLY", notice=mp.NOTICE, **mp.UNVERIFIED)
    # A review fingerprint for accidental cross-task reuse, not a signature.
    draft["fingerprint"] = hashlib.sha256(json.dumps(
        [draft, pin], sort_keys=True, allow_nan=False).encode()).hexdigest()
    return draft, pin


def main(argv=None):
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("project", type=Path)
    parser.add_argument("binding")
    parser.add_argument("receipt", type=Path)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--review", help="project-root review JSON basename")
    parser.add_argument("--confirm", action="store_true")
    parser.add_argument("--allow-missing-embedded-uscc", action="store_true")
    a = parser.parse_args(argv)
    try:
        need((a.preview and a.review is None and not a.confirm and not a.allow_missing_embedded_uscc)
             or (not a.preview and a.review and a.confirm), "CHOOSE_PREVIEW_OR_CONFIRM_REVIEW")
        draft, pin = preview(a.project, a.binding, a.receipt, a.pdf)
        if a.preview:
            out = dict(draft, review_template=dict(fingerprint=draft["fingerprint"],
                                                   entity_identifier="", prior_review=None,
                                                   prior_reason=""))
        else:
            review = mp.source_form(mp.project(a.project), a.review)
            mp.exact(review, "fingerprint entity_identifier prior_review prior_reason")
            need(review["fingerprint"] == draft["fingerprint"], "REVIEW_PREVIEW_AGAIN")
            pages = draft["pages"]
            observed = {k: item["value"] for k, item in draft["fields"].items()}
            observed.update(official_url=draft["official_url"], captured_at=draft["captured_at"],
                            date_basis="decision", publication_date="", declared_document_pages=pages,
                            files=[dict(path=pin["path"], kind="ORIGINAL_PDF", page_from=1, page_to=pages)])
            for k in ("entity_identifier", "prior_review", "prior_reason"):
                observed[k] = review[k]
            out = mp.capture(a.project, a.binding, observed, confirm=True,
                             allow_missing_identifier=a.allow_missing_embedded_uscc,
                             draft_source=dict(pin, expected_sha256=draft["expected_sha256"]))
        print(json.dumps(out, ensure_ascii=False, sort_keys=True))
        return 0
    except (mp.Refused, mp.bridge.NeedReview, od.DraftRefused) as err:
        code = str(err)
        print(code if re.fullmatch("[A-Z0-9_]{1,96}", code) else "REVIEW_REQUIRED", file=sys.stderr)
        return 3
    except (ValueError, OSError, KeyError, TypeError, RuntimeError, sqlite3.Error, OverflowError):
        print("LOCAL_DATA_OR_FILE_INVALID_OR_INCONSISTENT", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
