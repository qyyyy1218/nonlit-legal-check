from io import BytesIO
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile
from lztcore.excel import parse, main, NS, REL


def fixture(value="虚构甲", extra="", hidden=""):
    out = BytesIO()
    with ZipFile(out, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{NS[1:-1]}" xmlns:r="{REL[1:-1]}"><sheets><sheet r:id="r1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships><Relationship Id="r1" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f'''<worksheet xmlns="{NS[1:-1]}"><sheetData>
          <row r="1"><c r="A1" t="inlineStr"><is><t>名称</t></is></c></row>
          <row r="2" {hidden}><c r="A2" t="inlineStr">{extra}<is><t>{value}</t></is></c></row>
        </sheetData></worksheet>''')
    return out.getvalue()


class TextWorkbook(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(parse(fixture()), [["名称"], ["虚构甲"]])

    def test_refuse(self):
        for raw in [fixture(" =2"), fixture(extra="<f>SUM(A1)</f>"),
                    fixture(hidden='hidden="1"'), fixture("@x")]:
            with self.assertRaises(ValueError):
                parse(raw)

    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d)/"test.xlsx"
            dst = src.with_suffix(".csv")
            src.write_bytes(fixture())
            self.assertEqual(main([str(src), str(dst)]), 0)
            before = dst.read_bytes()
            self.assertEqual(main([str(src), str(dst)]), 2)
            self.assertEqual(dst.read_bytes(), before)
