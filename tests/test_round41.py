import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from lztcore.__main__ import main


class Round41(unittest.TestCase):
    def test_pending_and_leak_check(self):
        try:
            import openpyxl
        except ImportError:
            self.skipTest("workpaper extra")
        with tempfile.TemporaryDirectory() as td, contextlib.redirect_stdout(io.StringIO()) as log:
            f = Path(td)/"test.xlsx"
            book = openpyxl.Workbook()
            for i in range(3):
                book.create_sheet()
            book.active["A1"] = "SecretMarker"
            book.save(f)
            self.assertEqual(main(["layout-check", str(f)]),3)
            self.assertEqual(main(["layout-check", str(f),"--reference",str(f)]),0)
            book.active["A1"] = "=1+1"
            book.save(f)
            book.close()
            self.assertEqual(main(["layout-check", str(f)]),2)
            self.assertNotIn("SecretMarker",log.getvalue())

    def test_router(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["routes","demo"]),0)

