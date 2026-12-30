"""Build reproducible packages from an explicit allowlist, never project data."""
import argparse,hashlib,json,zipfile,tarfile,gzip,io
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
VERSION="0.2.0"
NAME="nonlit-webcheck-agent"
DISPLAY="非诉网核助手"
EN="Nonlit Legal Check"
DESC_ZH="面向IPO、再融资、并购及日常公司非诉业务，按已确认的清单执行官网查询、保留证据与可打印底稿；遇登录验证明确交接并继续其他任务。"
DESC_EN="Run authorized public-site legal due diligence, retain verifiable evidence, and create a printable review-ready workpaper. Resume blocked steps after normal authentication."
EXAMPLES_ZH=["读取我的网核Excel清单，确认主体、栏目和期间后继续官网核查。","查询指定上市公司的公开公告及监管措施，留存原始证据与时间来源。","恢复待核事项，校验文件并导出候选底稿。"]
EXAMPLES_EN=["Read my legal due diligence checklist and confirm scope before checking public sources.","Check public filings and regulatory decisions for a specified listed company and keep the original evidence.","Resume pending items, verify evidence files, and export a candidate workpaper."]
FILES=["SKILL.md","references/compatibility.md","references/data-providers.md","references/evidence-pdf.md","references/ledger.md","references/quickstart.md","references/sites.md","references/v2.md","references/visual-interaction.md","scripts/doctor.py","scripts/evidence_footer.py","scripts/ledger.py","scripts/workpaper.py","integrations/playwright-mcp/README.md","integrations/playwright-mcp/provider.py","integrations/playwright-mcp/package-lock.json","integrations/playwright-mcp/package.json"]
def enc(value):return json.dumps(value,ensure_ascii=False)
def metadata(source,style):
    if style=="portable":return source
    head,body=source.split("\n---\n",1)
    if not head.startswith("---\n"):raise ValueError("Invalid skill frontmatter")
    if style=="workbuddy":
        extra={"display_name":DISPLAY,"display_name_en":EN,"description_zh":DESC_ZH,"description_en":DESC_EN,"version":VERSION,"author":"qyyyy1218","examples_zh":EXAMPLES_ZH,"examples_en":EXAMPLES_EN}
    elif style=="skillhub":
        extra={"slug":NAME,"displayName":DISPLAY,"version":VERSION,"summary":DESC_ZH,"license":"Apache-2.0"}
    else:raise ValueError("Unknown format")
    lines=[]
    for k,v in extra.items():
        if isinstance(v,list):
            lines.append(k+":")
            lines.extend("  - "+enc(x) for x in v)
        else:lines.append(k+": "+enc(v))
    return head+"\n"+"\n".join(lines)+"\n---\n"+body
def contents(style):
    result={}
    for rel in FILES:
        p=ROOT/rel
        if not p.is_file():raise FileNotFoundError(rel)
        data=p.read_bytes()
        if rel=="SKILL.md":data=metadata(data.decode("utf-8").replace("\r\n","\n"),style).encode("utf-8")
        result[rel]=data
    return result
def write_files(base,entries):
    for rel,v in entries.items():
        p=base/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(v)
def make_zip(path,entries,prefix=NAME+"/"):
    path.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(path,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for rel,data in sorted(entries.items()):
            info=zipfile.ZipInfo(prefix+rel,(2026,12,30,0,0,0))
            info.compress_type=zipfile.ZIP_DEFLATED
            info.external_attr=0o100644<<16
            z.writestr(info,data)
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        assert set(z.namelist())=={prefix+p for p in entries}
    return hashlib.sha256(path.read_bytes()).hexdigest()
def make_dsh_tgz(path, entries):
    with path.open("wb") as raw,gzip.GzipFile(fileobj=raw,mode="wb",filename="",mtime=0) as gz,tarfile.open(fileobj=gz,mode="w",format=tarfile.PAX_FORMAT) as out:
        for rel,data in sorted(entries.items()):
            entry=tarfile.TarInfo("package/"+rel);entry.size=len(data);entry.mode=0o644;entry.mtime=0
            out.addfile(entry,io.BytesIO(data))
    with tarfile.open(path,"r:gz") as tgz:
        assert set(tgz.getnames())=={"package/"+p for p in entries}
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument("--output",type=Path,default=ROOT);args=a.parse_args()
    base=args.output.resolve()
    core=contents("portable")
    write_files(base/"packages/dsh/skills"/NAME,core)
    write_files(base/"plugins/nonlit-legal-check/skills"/NAME,core)
    legal={x:(ROOT/x).read_bytes() for x in ("LICENSE","NOTICE")}
    hashes={}
    for style in ("portable","workbuddy","skillhub"):
        file=f"nonlit-webcheck-agent-{style}-{VERSION}.zip"
        hashes[file]=make_zip(base/"dist"/file,contents(style)|legal)
    dsh_meta={name:(ROOT/"packages/dsh"/name).read_bytes() for name in ("package.json","cordis.patch.yml","README.md","LICENSE","NOTICE")}
    dsh_skill={"skills/"+NAME+"/"+name:data for name,data in core.items()}
    dsh_file=f"dsh-nonlit-legal-check-{VERSION}.tgz"
    hashes[dsh_file]=make_dsh_tgz(base/"dist"/dsh_file,dsh_meta|dsh_skill)
    (base/"dist"/"SHA256SUMS.txt").write_text("".join(f"{digest}  {file}\n" for file,digest in hashes.items()),encoding="ascii",newline="\n")
    print(json.dumps(hashes,indent=2))
if __name__=="__main__":main()
