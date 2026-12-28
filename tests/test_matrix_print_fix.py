import unittest
from lztcore import matrix_auto as m

class PrintBindingTests(unittest.TestCase):
    def test_szse_prefix_must_be_exact_company_cell(self):
        self.assertEqual(m.bind_sz_title('Company：Announcement: detail','Company','Announcement: detail'),'Announcement:detail')
        self.assertEqual(m.bind_sz_title('Company:Announcement','Company','Announcement'),'Announcement')
        self.assertEqual(m.bind_sz_title('Announcement','Company','Announcement'),'Announcement')
        self.assertIsNone(m.bind_sz_title('Other：Announcement','Company','Announcement'))
        self.assertIsNone(m.bind_sz_title('Company：Exact announcement','Company','Exact…'))
    def test_pdf_requires_order_and_duplicate_occurrences(self):
        m.verify_printed_titles('ABCXYZABC',['ABC','XYZ','ABC'])
        for text,titles in [('ABCXYZ',['ABC','XYZ','ABC']),('XYZABC',['ABC','XYZ']),('ABC…',['ABCXYZ']),('ABC',[''])]:
            with self.subTest(titles=titles):
                with self.assertRaises(m.Stop):m.verify_printed_titles(text,titles)
    def test_response_title_clean_markup_but_not_truncation(self):
        self.assertEqual(m.response_titles([{'title':'<em>Company</em> Announcement &amp; notice'}],'title'),['Company Announcement & notice'])
        with self.assertRaises(m.Stop):m.response_titles([{'title':'<em> </em>'}],'title')
    def test_cn_dom_exact_order_and_count(self):
        class Locator:
            def __init__(self, data):self.data=data
            def all_inner_texts(self):return self.data
        class Page:
            def __init__(self,data):self.data=data
            def locator(self,s):return Locator(self.data)
            def wait_for_timeout(self,ms):pass
        self.assertEqual(m.wait_rendered_titles(Page(['Alpha X','Beta']), 'cn',['Alpha X','Beta'],timeout=.1),['AlphaX','Beta'])
        for data in (['Alpha X'],['Beta','Alpha X'],['Alpha…','Beta']):
            with self.subTest(data=data):
                with self.assertRaises(m.Stop):m.wait_rendered_titles(Page(data),'cn',['Alpha X','Beta'],timeout=.001)
    def test_zero_requires_exact_visible_marker_and_no_rows(self):
        class Locator:
            def __init__(self,n):self.n=n;self.first=self
            def count(self):return self.n
            def wait_for(self,**kwargs):
                if not self.n:raise RuntimeError('not visible')
        class Page:
            def __init__(self,marker,rows):self.marker=marker;self.rows=rows
            def get_by_text(self,text,exact):
                assert text==m.SZ_EMPTY_TEXT and exact is True
                return Locator(self.marker)
            def locator(self,selector):return Locator(self.rows)
        self.assertEqual(m.wait_empty_state(Page(1,0),'sz'),m.SZ_EMPTY_TEXT)
        with self.assertRaises(m.Stop):m.wait_empty_state(Page(1,1),'sz')
        with self.assertRaises(RuntimeError):m.wait_empty_state(Page(0,0),'sz')

if __name__=='__main__':unittest.main()
