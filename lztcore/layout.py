"""Offline ordinal workbook comparison. No values, sheet names or filenames emitted."""
import argparse
import hashlib
import re


def safe_link(target):
    require(re.fullmatch(r"evidence/[^:%?#\\\x00-\x1f]+\.(?:pdf|png)", target) and
            all(x and x.strip(" .") == x for x in target.split("/")))


def check_tree(root, links, pin):
    manifest = root / "manifest.json"
    require(not manifest.is_symlink() and manifest.stat().st_size < 1000000)
    raw = manifest.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    require(not pin or pin == digest)
    hashes = json.loads(raw)["sha256"]
    for filename in ("wide.xlsx","ledger.json"):
        source = root / filename
        require(not source.is_symlink() and source.stat().st_size <= 16000000)
        require(hashlib.sha256(source.read_bytes()).hexdigest() == hashes[filename])
    ledger = root / "ledger.json"
    require(ledger.is_file() and not ledger.is_symlink() and ledger.stat().st_size < 16000000)
    records = json.loads(ledger.read_bytes())["records"]
    if "source_index.json" in hashes:
        from .wide import source_index
        source = root / "source_index.json"
        require(source.is_file() and not source.is_symlink() and source.stat().st_size <= 16000000)
        require(not getattr(source.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
        require(hashlib.sha256(source.read_bytes()).hexdigest() == hashes["source_index.json"])
        require(json.loads(source.read_bytes()) == source_index(records))
    else:
        # Backward compatibility for historic manifests; don't allow unbound sidecars.
        require(not (root / "source_index.json").exists())
    mapping_path=root/"project-mapping.json"
    if "project-mapping.json" in hashes:
        require(mapping_path.is_file() and not mapping_path.is_symlink() and mapping_path.stat().st_size <= 16000000)
        require(not getattr(mapping_path.lstat(),"st_file_attributes",0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
        require(hashlib.sha256(mapping_path.read_bytes()).hexdigest()==hashes["project-mapping.json"])
        mapping=json.loads(mapping_path.read_bytes())
        require(mapping.get("schema")=="wide-project-map-1" and mapping.get("verified") is False and mapping.get("legal_conclusion") is None)
        bindings=mapping.get("confirmed_mapping",{})
        require(len(bindings)==len(records) and set(bindings)=={r["id"] for r in records})
        for record in records:
            binding=bindings[record["id"]]
            require(all(binding[k]==record[k] for k in ("sheet","group","subject_id","subject","role","period","site")))
            require(record["verified"] is False and record["status"] in ("pending","blocked","partial","failed"))
            require(binding["evidence_sha256"]==[e["sha256"] for e in record["evidence"]])
            if "evidence_sources" in binding or any("source_metadata" in e for e in record["evidence"]):
                require(binding.get("evidence_sources")==[e.get("source_metadata") for e in record["evidence"]])
    else:require(not mapping_path.exists())
    expected = {}
    for record in records:
        for ev in record.get("evidence", []):
            name = ev["path"]
            safe_link(name)
            require(name not in expected)
            expected[name] = ev["sha256"]
    require(sorted(links) == sorted(expected))
    for record in records:
        names = [ev["path"] for ev in record.get("evidence", [])]
        if names:
            require(set(names).intersection(links))
    folder = root / "evidence"
    require(not getattr(folder.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    found = set()
    for item in folder.rglob("*"):
        require(not item.is_symlink() and not getattr(item.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
        if item.is_dir():
            continue
        name = item.relative_to(root).as_posix()
        require(name in expected and item.is_file())
        with item.open("rb") as f:
            require(hashlib.file_digest(f, "sha256").hexdigest() == expected[name])
        found.add(name)
    require(found == expected.keys())
    return {"manifest_sha256":digest,"pinned":bool(pin),"links":len(links),"files":len(found)}


def diagram(sheets):
    from openpyxl.utils.cell import range_boundaries, column_index_from_string
    lines = ['<svg xmlns="http://www.w3.org/2000/svg" width="1240" height="880">', '<rect width="100%" height="100%" fill="#fff"/>']
    for i, sheet in enumerate(sheets):
        rows, cols = sheet["size"]
        widths = [sheet["defaults"][0] or 9]*cols
        heights = [sheet["defaults"][1] or 15]*rows
        for k,lo,hi,v in sheet["widths"]:
            for j in range((lo or column_index_from_string(k))-1,min(hi or column_index_from_string(k),cols)):
                widths[j] = v
        for j,v in sheet["heights"]:
            if 1 <= j <= rows:
                heights[j-1] = v
        from itertools import accumulate
        xs = [20+620*(i%2)+580*n/sum(widths) for n in accumulate(widths, initial=0)]
        ys = [40+440*(i//2)+370*n/sum(heights) for n in accumulate(heights,initial=0)]
        lines.append(f'<text x="{xs[0]}" y="{ys[0]-12}">#{i+1} : {rows} x {cols}</text>')
        for x in xs:
            lines.append(f'<path d="M{x} {ys[0]}v370" stroke="#bac8d2"/>')
        for y in ys:
            lines.append(f'<path d="M{xs[0]} {y}h580" stroke="#bac8d2"/>')
        for area in sheet["merges"]:
            x,y,u,v = range_boundaries(area)
            lines.append(f'<rect x="{xs[x-1]}" y="{ys[y-1]}" width="{xs[u]-xs[x-1]}" height="{ys[v]-ys[y-1]}" fill="#c1e9e0" stroke="#14716e"/>')
    return "\n".join(lines+["</svg>"])

import json
import stat
import zipfile
from pathlib import Path

BENCH = [(43, 10), (5, 9), (9, 41), (37, 22)]


def require(condition):
    if not condition:
        raise ValueError("invalid or unsupported workbook")


def inspect(path, output):
    from openpyxl import load_workbook
    p = Path(path).absolute()
    require(p.suffix.lower() == ".xlsx" and p.is_file() and p.stat().st_size <= 16_000_000)
    for part in (p, *p.parents):
        require(not part.is_symlink() and not getattr(part.stat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    with zipfile.ZipFile(p) as z:
        names = z.namelist()
        require(len(set(names)) == len(names) <= 256 and sum(i.file_size for i in z.infolist()) <= 32000000)
        for name in names:
            n = name.lower()
            if output:
                require(not any(t in n for t in ("externallinks/", "vbaproject", "comments", "embeddings/", "drawings/", "media/", "customxml/", "signatures/")))
            if n.endswith((".xml", ".rels")):
                data = z.read(name).replace(b"\0", b"").upper()
                require(b"<!DOCTYPE" not in data and b"<!ENTITY" not in data)
                if output and n.endswith(".rels"):
                    from xml.etree.ElementTree import fromstring
                    for rel in fromstring(z.read(name)):
                        if rel.get("TargetMode","Internal") != "Internal":
                            require(rel.get("Type","").endswith("/hyperlink"))
                            safe_link(rel.get("Target",""))
                if n.startswith("xl/worksheets/") and n.endswith(".xml"):
                    from xml.etree.ElementTree import fromstring
                    from openpyxl.utils.cell import range_boundaries
                    area = 0
                    for m in fromstring(z.read(name)).iter("{*}mergeCell"):
                        x,y,u,v = range_boundaries(m.attrib["ref"])
                        require(1 <= x <= u <= 64 and 1 <= y <= v <= 2000)
                        area += (v-y+1)*(u-x+1)
                    require(area <= 128000)
    wb = load_workbook(p, read_only=False, data_only=False, keep_links=False)
    try:
        require(len(wb.worksheets) == len(wb.sheetnames) == 4)
        if output:
            require(not wb.defined_names)
        results = []
        links = []
        for w in wb:
            require(w.max_row <= 2000 and w.max_column <= 64)
            if output:
                require(w.sheet_state == "visible" and not w.defined_names)
                require(not any(d.hidden for d in (*w.column_dimensions.values(), *w.row_dimensions.values())))
            styles = {}
            for row in w.iter_rows():
                for c in row:
                    if output:
                        require(c.data_type != "f" and not c.comment)
                        if c.hyperlink:
                            safe_link(c.hyperlink.target)
                            links.append(c.hyperlink.target)
                    if c.has_style:
                        styles[c.coordinate] = tuple(str(getattr(c, k)) for k in ("alignment","font","border","fill","number_format"))
            results.append(dict(size=(w.max_row,w.max_column), merges=sorted(map(str,w.merged_cells.ranges)),
                widths=sorted((k,d.min,d.max,d.width) for k,d in w.column_dimensions.items()),
                heights=sorted((k,d.height) for k,d in w.row_dimensions.items() if d.height is not None),
                defaults=(w.sheet_format.defaultColWidth,w.sheet_format.defaultRowHeight),
                freeze=w.freeze_panes, margins=str(w.page_margins),
                print_area=str(w.print_area).split("!")[-1],titles=(w.print_title_cols,w.print_title_rows),
                page=(w.page_setup.orientation,w.page_setup.paperSize,w.page_setup.fitToHeight,w.page_setup.fitToWidth,
                      w.sheet_properties.pageSetUpPr.fitToPage if w.sheet_properties.pageSetUpPr else None),
                styles=styles))
        return results, links
    finally:
        wb.close()


def main(argv=None):
    ap = argparse.ArgumentParser(description="四表匿名结构比较；不输出单元格值")
    ap.add_argument("output")
    ap.add_argument("--reference")
    ap.add_argument("--pin")
    ap.add_argument("--tree",action="store_true")
    ap.add_argument("--diagram",type=Path)
    a = ap.parse_args(argv)
    try:
        out,links = inspect(a.output, True)
        ref = inspect(a.reference, False)[0] if a.reference else [{"size": s} for s in BENCH]
        diffs = [{"sheet":i,"size":o["size"],"different":[k for k in r if o[k] != r[k]]}
                 for i,(o,r) in enumerate(zip(out,ref),1)]
        ok = not any(t["different"] for t in diffs)
        state = "DIFFERENT" if not ok else "STRUCTURE_MATCH" if a.reference else "DIMENSIONS_ONLY"
        require(not a.pin or a.tree)
        require(not a.tree or Path(a.output).name == "wide.xlsx")
        tree = check_tree(Path(a.output).parent,links,a.pin) if a.tree else None
        if a.diagram:
            require(a.diagram.suffix.lower()==".svg")
            content = diagram(out)
            with a.diagram.open("x",encoding="utf8") as f:
                f.write(content)
        print(json.dumps(dict(state=state,tree=tree,sheets=diffs,content_checked=False)))
        return 0 if state == "STRUCTURE_MATCH" else 3
    except Exception:
        print('{"state":"UNSAFE_OR_INVALID"}')
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

