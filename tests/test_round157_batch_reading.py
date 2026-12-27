"""Synthetic native review reading/disclosure tests. No real website is opened."""
import copy
import unittest
from unittest.mock import patch
import test_round151_batch_review_ui as prior
from test_round151_batch_review_ui import H,NOTE
from lztcore import batch_review,workflow
from lztcore.batch_review_ui import source_label,SOURCE_FALLBACK

class ReadingTests(unittest.TestCase):
    setUp=prior.BatchReviewUi.setUp
    click=prior.BatchReviewUi.click
    open=prior.BatchReviewUi.open
    choose=prior.BatchReviewUi.choose
    preview=prior.BatchReviewUi.preview
    mutate=prior.BatchReviewUi.mutate
    def visible(self):
        w=self.w.details
        return str(w.tk.call(str(w),"get","-displaychars","1.0","end"))
    def test_exact_source_visible_via_disclosure_no_scope_hidden(self):
        self.open();self.preview("M03","M05")
        old=H(self.project/"workflow.db")
        fresh=self.w.fresh
        raw=self.w.details.get("1.0","end")
        visible=self.visible()
        self.assertNotIn(fresh["digest"],visible)
        self.assertTrue(self.w.details.tag_ranges("technical"))
        for i in fresh["items"]:
            self.assertIn(i["subject_name"],visible)
            self.assertIn(i["role_label"],visible)
            self.assertIn(i["matter"],visible)
            self.assertIn(i["start_date"],visible);self.assertIn(i["end_date"],visible)
            self.assertNotIn(i["revision"],visible)
            for flag in i["flags"]:self.assertIn(flag,visible)
            for r in i["reference_suggestions"]:
                self.assertIn(r["trigger"],visible);self.assertIn(r["suggestion"],visible)
                self.assertIn(r["article"],visible);self.assertIn(r["checked_on"],visible)
                self.assertIn(source_label(r["source"]),visible)
                self.assertIn(r["source"],raw);self.assertNotIn(r["source"],visible)
        self.assertIn(NOTE,visible)
        self.assertFalse(self.w.technical_open);self.assertFalse(self.w.checked.get())
        self.assertEqual(str(self.w.details.cget("state")),"disabled")
        self.assertFalse(self.w.technical_btn.instate(["disabled"]))
        self.click(self.w.technical_btn)
        self.assertTrue(self.w.technical_open)
        opened=self.visible()
        self.assertIn(fresh["digest"],opened)
        for i in fresh["items"]:
            self.assertIn(i["revision"],opened);self.assertIn(i["body_sha256"],opened)
            for r in i["reference_suggestions"]:self.assertIn(r["source"],opened)
        self.assertFalse(self.w.checked.get())
        self.click(self.w.technical_btn)
        self.assertFalse(self.w.technical_open)
        self.assertEqual(self.visible(),visible)
        self.assertEqual(H(self.project/"workflow.db"),old)
    def test_expansion_keeps_exact_preview_and_explicit_consent(self):
        self.open();self.preview("M03","M05");fresh=self.w.fresh
        self.click(self.w.confirm)
        self.assertTrue(self.w.checked.get())
        old=H(self.project/"workflow.db")
        self.click(self.w.technical_btn)
        self.assertIs(self.w.fresh,fresh);self.assertTrue(self.w.checked.get())
        self.assertEqual(list(self.w.selected),fresh["selected_ids"])
        self.assertEqual(self.w.note.get(),NOTE)
        self.click(self.w.technical_btn)
        self.assertIs(self.w.fresh,fresh);self.assertTrue(self.w.checked.get())
        self.assertEqual(H(self.project/"workflow.db"),old)
        with patch.object(batch_review,"commit",wraps=batch_review.commit) as c:
            self.click(self.w.commit_btn)
            c.assert_called_once_with(self.project,["M03","M05"],note=NOTE,digest=fresh["digest"],confirm=True)
        self.assertFalse(self.w.technical_open);self.assertTrue(self.w.technical_btn.instate(["disabled"]))
        self.assertNotIn(fresh["digest"],self.w.details.get("1.0","end"))
        self.assertEqual(workflow.snapshot(self.project)["M03"]["status"],"approved")
    def test_expanded_view_invalidates_with_note_select_and_overview(self):
        self.open();self.preview("M03");self.click(self.w.technical_btn);self.click(self.w.confirm)
        old=H(self.project/"workflow.db")
        f=self.w.fresh;oldhash=f["digest"]
        self.w.note.set("New local review reason");self.root.update()
        self.assertFalse(self.w.technical_open);self.assertIsNone(self.w.fresh);self.assertFalse(self.w.checked.get())
        self.assertTrue(self.w.technical_btn.instate(["disabled"]))
        self.assertNotIn(oldhash,self.w.details.get("1.0","end"))
        self.click(self.w.preview_btn);self.click(self.w.technical_btn);self.click(self.w.confirm)
        self.choose("M05")
        self.assertFalse(self.w.technical_open);self.assertIsNone(self.w.fresh)
        self.assertFalse(self.w.checked.get())
        self.click(self.w.preview_btn);self.click(self.w.technical_btn);self.click(self.w.confirm)
        self.click(self.app.overview_button);self.assertFalse(self.w.active)
        self.assertFalse(self.w.technical_open);self.assertIsNone(self.w.fresh);self.assertFalse(self.w.checked.get())
        self.click(self.app.home.primary);self.open()
        self.assertTrue(self.w.technical_btn.instate(["disabled"]))
        self.assertEqual(H(self.project/"workflow.db"),old)


    def test_encoded_controls_separators_and_unexpected_authority(self):
        base="https://www.csrc.gov.cn/archive/"
        for segment in ("forged%0Anew-line.pdf","nul%00name.pdf","bidi%E2%80%AEname.pdf",
                        "isolate%E2%81%A6.pdf","zwj%E2%80%8D.pdf","part%2Fname.pdf",
                        "part%5Cname.pdf","part%EF%BC%8Fname.pdf","part%EF%B9%A8name.pdf","part%252Fname.pdf",
                        "part%3Fname.pdf","part%23name.pdf","bad%FFname.pdf","rtl%D8%A7name.pdf"):
            with self.subTest(segment=segment):
                label=source_label(base+segment)
                self.assertIn(segment,label)
                self.assertIn("原编码",label)
                self.assertNotIn("\n",label);self.assertNotIn("\x00",label)
                self.assertNotIn("\u202e",label);self.assertNotIn("\u2066",label)
                self.assertNotIn("\u200d",label)
        self.assertIn("archive%0Aforged/content.shtml",source_label(base+"archive%0Aforged/content.shtml"))
        self.assertIn("www.csrc.gov.cn:8443",source_label("https://www.csrc.gov.cn:8443/archive/file.pdf"))
        self.assertIn("archive/content.shtml",source_label(base+"content.shtml"))
        self.assertIn("链接文件名：首次公开.pdf",source_label(base+"%E9%A6%96%E6%AC%A1%E5%85%AC%E5%BC%80.pdf"))
        for u in ("http://www.csrc.gov.cn/archive/file.pdf",
                  "https://unverified.test/archive/file.pdf",
                  "https://synthetic-user:local-fake-secret@www.csrc.gov.cn/archive/file.pdf",
                  "https://www.csrc.gov.cn:70000/archive/file.pdf",
                  "https://www.csrc.gov.cn/archive/file.pdf?token=synthetic",
                  "https://www.csrc.gov.cn/archive/file.pdf#section",
                  "https://www.csrc.gov.cn/archive/raw\nline.pdf",
                  "https://www.csrc.gov.cn/archive/raw\u202e.pdf",
                  r"https://www.csrc.gov.cn/archive/file\name.pdf"):
            with self.subTest(url=u):
                label=source_label(u)
                self.assertEqual(label,SOURCE_FALLBACK)
                self.assertNotIn("local-fake-secret",label)
    def test_real_text_disclosure_retains_escaped_original_without_forged_lines(self):
        self.open();self.preview("M03","M05")
        old=H(self.project/"workflow.db")
        existing=self.w.fresh
        synthetic=copy.deepcopy(existing)
        first=synthetic["items"][0]
        original=first["reference_suggestions"][0]
        links=[
            "https://www.csrc.gov.cn/archive/fake%0Aconfirm.pdf",
            "https://www.csrc.gov.cn/archive/nul%00name.pdf",
            "https://www.csrc.gov.cn/archive/bidi%E2%80%AEname.pdf",
            "https://www.csrc.gov.cn/archive/encoded%2Fname.pdf",
            "https://www.csrc.gov.cn:8443/archive/content.shtml"]
        first["reference_suggestions"]=[dict(original,source=url) for url in links]
        # Renderer-only fault injection. Real pinned catalog remains untouched;
        # do not replace valid backend preview, approval context, or commit.
        self.w.render_preview(synthetic)
        self.assertIs(self.w.fresh,existing)
        display=self.visible()
        for url in links:
            self.assertNotIn(url,display)
            self.assertIn(source_label(url),display)
        self.assertNotIn("\x00",display);self.assertNotIn("\u202e",display)
        self.assertNotIn("fake\nconfirm.pdf",display)
        self.assertFalse(self.w.checked.get())
        self.click(self.w.technical_btn)
        for url in links:self.assertIn(url,self.visible())
        self.assertIs(self.w.fresh,existing);self.assertFalse(self.w.checked.get())
        self.click(self.w.technical_btn)
        self.assertEqual(H(self.project/"workflow.db"),old)

if __name__=="__main__":unittest.main(verbosity=2)

