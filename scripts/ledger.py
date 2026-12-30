#!/usr/bin/env python3
"""Local, provider-neutral progress ledger. It never performs a web request."""
import argparse, csv, hashlib, json, os, re, sys, tempfile, zipfile
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, parse_qsl

STATUSES = ("PENDING", "RUNNING", "BLOCKED_LOGIN", "BLOCKED_CAPTCHA",
            "BLOCKED_AUTH", "BLOCKED_INPUT", "BLOCKED_ACCESS", "PARTIAL", "CAPTURED", "ERROR", "EXCLUDED")
FIELDS = ("id", "target", "site", "query", "start", "end", "status")
ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
SENSITIVE = {"token", "access_token", "sid", "session", "password", "apikey", "api_key", "authorization"}

def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")

def url(value, *, public_http=False):
    u = urlsplit(value)
    if u.scheme not in (("https", "http") if public_http else ("https",)) or not u.hostname or u.username or u.password:
        raise ValueError("必须是真实 HTTPS URL；实际公开HTTP结果仅允许显式标记，不含账号密码")
    if any(k.lower() in SENSITIVE for k, _ in parse_qsl(u.query)):
        raise ValueError("URL 包含可能的凭据/会话参数，不得登记；请提供可追溯安全链接")
    return value

def project(path):
    p = Path(path).expanduser().resolve(strict=True)
    if not p.is_dir():
        raise ValueError("项目必须是现有目录")
    return p

def path_in(root, path, *, exists=True):
    p = (root / path).resolve(strict=exists)
    if not p.is_relative_to(root) or p == root:
        raise ValueError("文件路径须在项目目录内")
    return p

def ledger_path(root):
    return path_in(root, ".netcheck-agent/ledger.json", exists=False)

@contextmanager
def writer(root):
    f = ledger_path(root)
    f.parent.mkdir(exist_ok=True)
    lock = f.parent / ".write.lock"
    fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    try:
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        yield f
    finally:
        lock.unlink(missing_ok=True)

def atomic(f, data):
    fd, temp = tempfile.mkstemp(dir=f.parent, prefix=".ledger-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as s:
            json.dump(data, s, ensure_ascii=False, indent=2)
            s.flush()
            os.fsync(s.fileno())
        os.replace(temp, f)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)

def read(root):
    f = ledger_path(root)
    data = json.loads(f.read_text(encoding="utf-8"))
    if data.get("schema") != 1 or not isinstance(data.get("tasks"), list):
        raise ValueError("进度账本格式不支持")
    return data

def artifact(root, raw, kind):
    p = path_in(root, raw)
    if not p.is_file():
        raise ValueError("证据不是文件")
    h = hashlib.sha256()
    with p.open("rb") as f:
        header = f.read(8)
        if kind in ("png", "blocker_png") and header != b"\x89PNG\r\n\x1a\n":
            raise ValueError("截图不是 PNG")
        if kind == "original" and p.suffix.lower() in (".docx", ".xlsx"):
            if not header.startswith(b"PK"):
                raise ValueError("官网附件不是有效 Office ZIP 文件")
            try:
                with zipfile.ZipFile(p) as z:
                    expected="word/document.xml" if p.suffix.lower()==".docx" else "xl/workbook.xml"
                    if "[Content_Types].xml" not in z.namelist() or expected not in z.namelist():
                        raise ValueError("官网附件内容类型不符")
            except zipfile.BadZipFile as exc:
                raise ValueError("官网附件不是有效 Office ZIP 文件") from exc
        elif kind not in ("png", "blocker_png") and not header.startswith(b"%PDF-"):
            raise ValueError("PDF 文件格式不符；原件也可为 DOCX/XLSX")
        h.update(header)
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return {"kind": kind, "path": p.relative_to(root).as_posix(), "sha256": h.hexdigest(), "bytes": p.stat().st_size}

def initialize(root, file):
    with writer(root) as f:
        if f.exists():
            raise ValueError("已有账本；请继续原账本或另建项目，不覆盖")
        rows = []
        seen = set()
        with Path(file).open("r", encoding="utf-8-sig", newline="") as s:
            reader = csv.DictReader(s)
            if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames) or not set(FIELDS).issubset(reader.fieldnames):
                raise ValueError("确认清单必须包含唯一表头：" + ", ".join(FIELDS))
            for row in reader:
                r = {k: (row.get(k) or "").strip() for k in FIELDS}
                if not ID.fullmatch(r["id"]) or r["id"] in seen:
                    raise ValueError("任务编号缺失、非法或重复")
                if not r["target"] or not r["query"] or r["status"] not in ("PENDING", "EXCLUDED"):
                    raise ValueError(f"{r['id']} 缺主体/查询词，或不是批准待查/排除项")
                url(r["site"])
                if bool(r["start"]) != bool(r["end"]):
                    raise ValueError("须同时填写起止日期或明确无期间")
                if r["start"] and date.fromisoformat(r["start"]) > date.fromisoformat(r["end"]):
                    raise ValueError("核查日期倒置")
                seen.add(r["id"])
                rows.append({**r, "note": "", "source": "", "at": "", "artifacts": [], "history": []})
        if not rows:
            raise ValueError("确认清单无任务")
        atomic(f, {"schema": 1, "updated_at": now(), "tasks": rows})

def update(root, args):
    with writer(root) as f:
        data = read(root)
        matches = [t for t in data["tasks"] if t["id"] == args.id]
        if len(matches) != 1:
            raise ValueError("任务编号不存在/重复")
        t = matches[0]
        old, new = t["status"], args.status
        if new in ("PENDING", "EXCLUDED") or old in ("CAPTURED", "EXCLUDED"):
            raise ValueError("禁止重写终态/范围；新增核查轮次请另建任务")
        if new != "RUNNING" and old != "RUNNING":
            raise ValueError("必须先进入 RUNNING 并观察实际页面")
        if not args.note.strip():
            raise ValueError("必须提供可核查的状态说明")
        if new == "RUNNING" and old == "RUNNING":
            raise ValueError("已在执行，不重复启动")
        artifacts = []
        for kind in ("pdf", "png", "original", "blocker_png"):
            raw = getattr(args, kind)
            if raw:
                artifacts.append(artifact(root, raw, kind))
        if len({x["path"].lower() for x in artifacts}) != len(artifacts):
            raise ValueError("查询页、截图、原件不能重复引用同一文件")
        if new == "CAPTURED" and (not args.pdf or not args.png):
            raise ValueError("CAPTURED 必须包含真实查询 PDF 和 PNG；缺项标 PARTIAL")
        if new.startswith("BLOCKED_") or new == "ERROR":
            if any(a["kind"] != "blocker_png" for a in artifacts):
                raise ValueError("阻塞/失败仅可登记 --blocker-png，不得混入查询候选")
        elif artifacts and (new not in ("CAPTURED", "PARTIAL") or any(a["kind"] == "blocker_png" for a in artifacts)):
            raise ValueError("查询证据仅允许登记为 CAPTURED/PARTIAL，阻塞截图单独登记")
        if new == "PARTIAL" and (not args.source or not args.at):
            raise ValueError("PARTIAL 必须记录实际结果来源和带时区的观察时间；仅打开入口而无结果应标 ERROR/相应 BLOCKED")
        if args.public_http_source and not args.source:
            raise ValueError("--public-http-source 必须伴随实际源网址")
        if artifacts or args.source or args.at:
            if not args.source or not args.at:
                raise ValueError("源网址和实际采集时间必须同时记录")
            url(args.source, public_http=args.public_http_source)
            if args.public_http_source and urlsplit(args.source).scheme != "http":
                raise ValueError("--public-http-source 仅用于实际观测 HTTP 结果")
            dt = datetime.fromisoformat(args.at)
            if dt.utcoffset() is None:
                raise ValueError("实际采集时间必含时区")
        t["history"].append({k: t.get(k) for k in ("status", "note", "source", "at", "artifacts", "transport")} | {"changed_at": now()})
        t.update(status=new, note=args.note.strip(), source=args.source or "", at=args.at or "", artifacts=artifacts, transport="HTTP_PUBLIC_OBSERVED" if args.public_http_source else ("HTTPS" if args.source else ""))
        data["updated_at"] = now()
        atomic(f, data)

def verify(root, data):
    problems = []
    total = 0
    for t in data["tasks"]:
        for item in t.get("artifacts", []) + [a for event in t.get("history", []) for a in event.get("artifacts", [])]:
            total += 1
            try:
                fresh = artifact(root, item["path"], item["kind"])
                if fresh["sha256"] != item["sha256"] or fresh["bytes"] != item["bytes"]:
                    raise ValueError("证据内容与登记哈希不一致")
            except (ValueError, OSError, KeyError) as e:
                problems.append({"id": t["id"], "path": item.get("path"), "problem": str(e)})
        if t["status"] == "CAPTURED" and not {"pdf", "png"}.issubset({a.get("kind") for a in t.get("artifacts", [])}):
            problems.append({"id": t["id"], "problem": "候选取证缺查询PDF/PNG"})
    return {"status": "BLOCKED" if problems else "HUMAN_REVIEW_REQUIRED", "checked_files": total,
            "problems": problems, "note": "本地哈希完整性检查，不证明来源真实性/覆盖完整性/律师结论"}

def export_csv(root, data, target):
    report = verify(root, data)
    if report["problems"]:
        raise ValueError("证据完整性检查失败，禁止导出候选汇总")
    path = path_in(root, target, exists=False)
    if path.suffix.lower() != ".csv" or not path.parent.is_dir():
        raise ValueError("输出应为项目内现有目录中的 CSV 路径")
    # Prevent spreadsheet formula execution for values sourced from websites/notes.
    def safe(value):
        value = str(value or "")
        return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")) else value
    with path.open("x", encoding="utf-8-sig", newline="") as out:
        w = csv.writer(out)
        w.writerow(["编号","主体","官网","查询词","开始日期","结束日期","状态","反馈","来源","采集时间","证据相对路径","证据SHA256","传输标记","人工复核"])
        for t in data["tasks"]:
            a=t.get("artifacts", [])
            w.writerow([safe(t.get(k)) for k in FIELDS] + [safe(t.get("note")),safe(t.get("source")),safe(t.get("at")),
                       safe("; ".join(i["path"] for i in a)),safe("; ".join(i["sha256"] for i in a)),safe(t.get("transport")),"待律师复核"])
    return path

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("init", "list", "set", "verify", "export"):
        p = sub.add_parser(name)
        p.add_argument("--project", required=True)
        if name == "init":
            p.add_argument("--csv", required=True)
        elif name == "export":
            p.add_argument("--output", required=True)
        elif name == "set":
            p.add_argument("--id", required=True)
            p.add_argument("--status", required=True, choices=STATUSES)
            p.add_argument("--note", required=True)
            p.add_argument("--public-http-source", action="store_true", help="Record an actually observed public official HTTP result; never changes browser security.")
            for name in ("source", "at", "pdf", "png", "original", "blocker-png"):
                p.add_argument("--" + name)
    a = parser.parse_args()
    try:
        r = project(a.project)
        if a.command == "init":
            initialize(r, a.csv)
        elif a.command == "set":
            update(r, a)
        data = read(r)
        if a.command == "verify":
            report=verify(r,data)
            print(json.dumps(report,ensure_ascii=False,indent=2))
            return 2 if report["problems"] else 0
        elif a.command == "export":
            print(f"本地候选汇总已导出：{export_csv(r,data,a.output)}")
        elif a.command == "list":
            print(json.dumps(data, ensure_ascii=False, indent=2))
        else:
            print(f"已写入本地进度：{len(data['tasks'])} 项；无联网/正式结论")
        return 0
    except (ValueError, OSError, KeyError, csv.Error) as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
