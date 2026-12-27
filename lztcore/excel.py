"""Conservative single-sheet text-only XLSX interchange, without executing Excel."""
import argparse
import csv
from io import BytesIO, StringIO
from pathlib import Path
import re
import stat
import xml.etree.ElementTree as ET
import zipfile

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
LIMIT = 4 * 1024 * 1024


def check(ok):
    if not ok:
        raise ValueError("unsupported workbook or path")


def local(p):
    check(".." not in p.parts and not str(p).startswith(("//", "\\\\"))
          and ":" not in str(p)[len(p.drive):] and (not p.drive or p.is_absolute()))
    p = p.absolute()
    for parent in reversed(p.parents):
        s = parent.lstat()
        check(stat.S_ISDIR(s.st_mode) and not getattr(s, "st_file_attributes", 0) & 1024)
    return p


def parse(data):
    with zipfile.ZipFile(BytesIO(data)) as z:
        names = z.namelist()
        check(len(names) <= 40 and len(set(n.lower() for n in names)) == len(names))
        check(sum(i.file_size for i in z.infolist()) <= LIMIT)
        check([n for n in names if n.startswith("xl/worksheets/")] == ["xl/worksheets/sheet1.xml"])
        check(not any(n.lower().endswith(".bin") or "externallinks" in n.lower() for n in names))

        def xml(name):
            raw = z.read(name)
            check(b"<!" not in raw and b"\0" not in raw)
            return ET.fromstring(raw.decode("utf-8-sig"))

        book = xml("xl/workbook.xml")
        sheets = book.findall(f"{NS}sheets/{NS}sheet")
        check(len(sheets) == 1 and sheets[0].get("state", "visible") == "visible")
        rels = xml("xl/_rels/workbook.xml.rels")
        linked = [r for r in rels if r.get("Id") == sheets[0].attrib[REL+"id"]]
        check(len(linked) == 1 and linked[0].get("TargetMode", "Internal") == "Internal"
              and linked[0].get("Target") in ("/xl/worksheets/sheet1.xml", "worksheets/sheet1.xml"))
        sheet = xml("xl/worksheets/sheet1.xml")
        check(all(node.tag not in {NS+"f", NS+"mergeCells", NS+"hyperlinks", NS+"autoFilter"}
                  and node.get("hidden", "0") in ("0", "false") for node in sheet.iter()))

        def text(node):
            check(node is not None and len(node) == 1 and node[0].tag == NS+"t")
            return node[0].text or ""

        shared = [text(n) for n in xml("xl/sharedStrings.xml")] if "xl/sharedStrings.xml" in names else []
        rows = []
        for i, row in enumerate(sheet.findall(f"{NS}sheetData/{NS}row"), 1):
            check(i <= 2001 and row.get("r") == str(i) and 0 < len(row) <= 26)
            fields = [""] * (len(rows[0]) if rows else len(row))
            last = -1
            for c in row:
                pos = c.attrib["r"]
                check(c.tag == NS+"c" and re.fullmatch("[A-Z]" + str(i), pos))
                j = ord(pos[0]) - 65
                check(last < j < len(fields))
                last = j
                if not len(c):
                    value = ""
                elif c.get("t") == "inlineStr":
                    value = text(c.find(NS+"is"))
                else:
                    check(c.get("t") == "s")
                    idx = int(c.findtext(NS+"v", "-1"))
                    check(0 <= idx < len(shared))
                    value = shared[idx]
                check(len(value) <= 512 and value.isprintable()
                      and not value.lstrip().startswith(("=", "+", "-", "@")))
                fields[j] = value
            check(any(fields))
            rows.append(fields)
        check(len(rows) > 1 and all(rows[0]) and len(set(rows[0])) == len(rows[0]))
        return rows


def main(argv):
    p = argparse.ArgumentParser(prog="lzt-review excel")
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    a = p.parse_args(argv)
    try:
        src, dst = local(a.source), local(a.output)
        check(src.suffix.lower() == ".xlsx" and dst.suffix.lower() == ".csv")
        s = src.lstat()
        check(stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and s.st_size <= LIMIT
              and not getattr(s, "st_file_attributes", 0) & 1024)
        rows = parse(src.read_bytes())
        buf = StringIO(newline="")
        csv.writer(buf).writerows(rows)
        data = buf.getvalue().encode("utf-8-sig")
        with dst.open("xb") as f:
            f.write(data)
        check(dst.read_bytes() == data)
        print("CSV_ONLY", len(rows)-1)
        return 0
    except Exception as e:
        print("STOP:", type(e).__name__)
        return 2
