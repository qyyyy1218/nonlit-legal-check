"""Local review ledger for 非诉网核助手. No network or provider authorization."""
import argparse
import csv
import hashlib
import html
import json
import os
import re
import sqlite3
import stat
import sys
from collections import Counter
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path

from . import scope, project_roles as pr

SUBJECTS = "subject_id,role,name,parent_id,holding_pct".split(",")
MATTERS = "matter_id,subject_id,project_type,board,start_date,end_date,matter".split(",")
ROLES = dict(pr.ROLE_LABELS)
DB = "workflow.db"


class ReviewRequired(Exception):
    pass


def check(ok, message):
    if not ok:
        raise ValueError(message)


def clean(value, label):
    value = value.strip()
    check(value and value.isprintable(), f"{label}: 缺失或含控制字符")
    return value


def rows(path, fields, optional=()):
    data = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        check(next(reader, None) == fields, f"{path.name}: 表头不符")
        for line in reader:
            where = f"{path.name}:{reader.line_num}"
            check(len(line) == len(fields), f"{where}: 列数错误")
            item = {k: clean(v, f"{where} {k}") if v.strip() or k not in optional else ""
                    for k, v in zip(fields, line)}
            key = item[fields[0]]
            check(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key), f"{where}: ID 格式错误")
            check(key not in data, f"{where}: 重复 ID {key}")
            data[key] = item
    check(data, f"{path.name}: 无数据")
    return data


def build(subject_path, matter_path):
    subjects = rows(subject_path, SUBJECTS, ("parent_id", "holding_pct"))
    matters = rows(matter_path, MATTERS)
    return build_records(subjects, matters)


def build_records(subjects, matters):
    check(len({(m["project_type"], m["board"]) for m in matters.values()}) == 1, "不允许混用项目类型或板块")
    project=next(iter(matters.values()))["project_type"]
    check(project in pr.PROJECT_TYPES, "未知项目类型")
    check(pr.board_allowed(project,next(iter(matters.values()))["board"]),"可转债、股权激励、上市公司收购和持续督导仅明确支持沪市主板、深市主板、科创板或创业板")
    primary=pr.primary_role(project);roots=pr.root_roles(project)
    names = Counter(s["name"] for s in subjects.values())
    check(sum(s["role"] == primary for s in subjects.values()) == 1, "必须有且仅有一个明确项目主主体")
    check(pr.supporting_roles_present(project,[s["role"] for s in subjects.values()]),"上市公司收购须有明确企业收购人，持续督导须有明确保荐机构")
    for key, s in subjects.items():
        role, pct = s["role"], s["holding_pct"]
        check(pr.allowed(project,role), f"{key}: 角色不适用于该项目")
        if pct:
            check(role == "subsidiary" and re.fullmatch(
                r"(?:[0-9]{1,2}(?:\.[0-9]+)?|100(?:\.0+)?)", pct), f"{key}: 持股比例错误")
        if role in roots:
            check(not s["parent_id"], f"{key}: 独立项目主体不得虚构所属关系")
        seen = {key}
        node = s
        while node["role"] not in roots:
            parent = node["parent_id"]
            check(parent not in seen, f"{key}: 循环归属")
            seen.add(parent)
            check(parent in subjects and pr.permitted_parent(project,node["role"],subjects[parent]["role"]),
                  f"{key}: 缺失或无效的所属企业")
            node = subjects[parent]

    check(len({(m["project_type"], m["board"]) for m in matters.values()}) == 1,
          "不得混合项目类型或板块")
    signatures = set()
    tasks = {}
    for key, m in matters.items():
        sid = m["subject_id"]
        check(sid in subjects, f"{key}: 找不到主体 {sid}")
        check(m["project_type"] in pr.PROJECT_TYPES, f"{key}: 项目类型错误")
        for field in ("start_date", "end_date"):
            raw = m[field]
            check(date.fromisoformat(raw).isoformat() == raw, f"{key}: 日期要求 YYYY-MM-DD")
        check(m["start_date"] <= m["end_date"], f"{key}: 期间倒置")
        signature = tuple(m[k] for k in MATTERS[1:])
        check(signature not in signatures, f"{key}: 重复事项")
        signatures.add(signature)
        s = subjects[sid]
        plan = scope.suggest(m["project_type"], ROLES[s["role"]])
        flags = []
        if names[s["name"]] > 1:
            flags.append("同名，按 ID 辨识")
        if s["role"] == "subsidiary" and not s["holding_pct"]:
            flags.append("持股比例未知")
        if not plan["suggestions"]:
            flags.append("无映射，需人工拟查")
        tasks[key] = dict(subject=s, matter=m, plan=plan, flags=flags,
                          status="pending", history=[], evidence=[])
    missing = subjects.keys() - {m["subject_id"] for m in matters.values()}
    check(not missing, f"主体缺少事项: {sorted(missing)}")
    return tasks


def dump(obj):
    return json.dumps(obj, ensure_ascii=False)


def initialize(root, subjects, matters, demo=False):
    tasks = build(subjects, matters)
    if not demo:
        root.mkdir()
    with closing(sqlite3.connect(root / DB)) as db, db:
        db.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY, body TEXT NOT NULL)")
        db.executemany("INSERT INTO tasks VALUES (?, ?)",
                       ((key, dump(task)) for key, task in tasks.items()))


def connect(root):
    path = root / DB
    check(path.is_file() and not path.is_symlink(), "项目数据库缺失或为链接")
    return sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)


def snapshot(root):
    with closing(connect(root)) as db:
        return {key: json.loads(body) for key, body in db.execute("SELECT id,body FROM tasks ORDER BY id")}


def fingerprint(path):
    before = path.lstat()
    check(stat.S_ISREG(before.st_mode) and before.st_size, "须指定非空普通文件")
    digest = hashlib.sha256()
    count = 0
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(65536), b""):
            count += len(block)
            digest.update(block)
    after = path.lstat()
    check(before.st_size == count == after.st_size and before.st_mtime_ns == after.st_mtime_ns
          and before.st_ino == after.st_ino, "读取期间文件变化")
    return dict(filename=clean(path.name, "文件名"), size=count, sha256=digest.hexdigest())


def recheck(root, key, file):
    """Compare exactly one selected file; never resolve a path from the ledger."""
    task = snapshot(root).get(key)
    check(task, "未知事项")
    records = [r for r in task["evidence"] if r["filename"] == file.name]
    check(records, "该事项没有同名登记材料")
    current = fingerprint(file)
    check(any(all(r[k] == v for k, v in current.items()) for r in records),
          "材料与已登记版本不一致")
    print(dump(dict(action="recheck", matter_id=key, matched_registration=current,
                    verified=False)))


def batch_review_schema(db):
    """The existing workflow table and no hidden side-effecting trigger."""
    check(db.execute("PRAGMA journal_mode").fetchone()[0] in ("delete", "truncate", "persist"), "BATCH_DB_JOURNAL")
    check(db.execute("SELECT type,sql FROM sqlite_master WHERE name='tasks'").fetchone() ==
          ("table", "CREATE TABLE tasks (id TEXT PRIMARY KEY, body TEXT NOT NULL)"), "BATCH_DB_SCHEMA")
    check(not db.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchone(), "BATCH_DB_TRIGGER")


def batch_review_binding(db, source, identity):
    """Best-effort actual opened-path check, never a filesystem-handle lock."""
    from . import manual_public as mp, proof
    links = db.execute("PRAGMA database_list").fetchall()
    main = [entry[2] for entry in links if entry[1] == "main"]
    check(len(main) == 1 and isinstance(main[0], str) and Path(main[0]).is_absolute() and
          os.path.normcase(os.path.normpath(main[0])) == os.path.normcase(str(source)),
          "BATCH_DB_BINDING_CHANGED")
    check(proof.safe_path(source) == source and mp.identity(source.parent) == identity,
          "BATCH_PROJECT_CHANGED")


def batch_review_context(db):
    """Reconstruct the current structural import using the normal build constraints.
    Mutable approval history and registered evidence are not batch context.
    No claim about the actual legal identity or authenticity of supplied facts.
    """
    from . import queueplan
    from .scope import unique
    subjects, matters, stored = {}, {}, {}
    count = size = 0
    try:
        for key, body in db.execute("SELECT id,body FROM tasks ORDER BY id"):
            count += 1
            check(count <= 2000 and isinstance(body, str), "BATCH_CONTEXT_LIMIT")
            size += len(body.encode("utf8"))
            check(size <= 16*1024**2, "BATCH_CONTEXT_LIMIT")
            raw = json.loads(body, object_pairs_hook=unique)
            s, m = raw["subject"], raw["matter"]
            check(set(s)==set(SUBJECTS) and set(m)==set(MATTERS), "BATCH_CONTEXT_INVALID")
            for item, fields, optional in [(s,SUBJECTS,("parent_id","holding_pct")),(m,MATTERS,())]:
                check(all(isinstance(item[k],str) and item[k] == item[k].strip() and
                          ((item[k] and item[k].isprintable()) or (k in optional and item[k]==""))
                          for k in fields), "BATCH_CONTEXT_INVALID")
                check(re.fullmatch(r"[A-Za-z0-9_-]{1,64}",item[fields[0]]), "BATCH_CONTEXT_INVALID")
            check(key==m["matter_id"] and s["subject_id"]==m["subject_id"], "BATCH_CONTEXT_INVALID")
            sid=s["subject_id"]
            check(sid not in subjects or subjects[sid]==s, "BATCH_CONTEXT_INVALID")
            subjects[sid]=s
            matters[key]=m
            stored[key]=(raw["flags"],raw["plan"])
        check(subjects and matters, "BATCH_CONTEXT_INVALID")
        rebuilt = build_records(subjects, matters)
        for key, task in rebuilt.items():
            check(stored[key]==(task["flags"],task["plan"]), "BATCH_CONTEXT_RISK_OR_PLAN_CHANGED")
        return queueplan.digest([subjects,matters,stored])
    except Exception as exc:
        if str(exc) in ("BATCH_CONTEXT_LIMIT","BATCH_CONTEXT_RISK_OR_PLAN_CHANGED"):
            raise
        raise ValueError("BATCH_CONTEXT_INVALID") from None


def batch_review_task(key, body):
    """Pure current-plan validation; never grants a separate authority."""
    from . import queueplan
    check(isinstance(body, str) and len(body.encode("utf-8")) <= 2*1024**2, "BATCH_TASK_SIZE")
    task = json.loads(body)
    t = queueplan.read_task(key, body)
    check(t["review"] == "pending", "BATCH_PENDING_ONLY")
    check(pr.allowed(t["project_type"], t["role"]) and pr.board_allowed(t["project_type"], t["board"]),
          "BATCH_ROLE_OR_BOARD")
    check(date.fromisoformat(t["start_date"]).isoformat() == t["start_date"] and
          date.fromisoformat(t["end_date"]).isoformat() == t["end_date"] and t["start_date"] <= t["end_date"],
          "BATCH_PERIOD")
    check(task["plan"] == scope.suggest(t["project_type"], ROLES[t["role"]]), "BATCH_PLAN_CHANGED")
    check(not task["evidence"], "BATCH_PENDING_HAS_EVIDENCE")
    return task, t


def update(root, key, action, note, file=None, *, expected_plan=None):
    note = clean(note, "说明")
    # Optional optimistic guard ONLY for explicit batch plan approval.
    # The legacy single-item invocation does not pass expected_plan.
    if expected_plan is not None:
        from . import manual_public as mp, proof
        check(action == "approve" and file is None and isinstance(expected_plan, dict) and
              set(expected_plan) == {"project_identity", "revision", "body_sha256", "note_sha256", "context_sha256"} and
              all(isinstance(v, str) and re.fullmatch(r"[0-9a-f]{64}", v) for v in expected_plan.values()),
              "BATCH_GUARD_FORMAT")
        root = mp.project(root)
        source = proof.safe_path(root / DB)
        check(mp.identity(root) == expected_plan["project_identity"], "BATCH_PROJECT_CHANGED")
        check(hashlib.sha256(note.encode("utf-8")).hexdigest() == expected_plan["note_sha256"], "BATCH_NOTE_CHANGED")
    with closing(connect(root)) as db, db:
        if expected_plan is not None:
            batch_review_binding(db, source, expected_plan["project_identity"])
            db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE")
        if expected_plan is not None:
            batch_review_schema(db)
            batch_review_binding(db, source, expected_plan["project_identity"])
        row = db.execute("SELECT body FROM tasks WHERE id=?", (key,)).fetchone()
        check(row, f"未知事项 ID: {key}")
        if expected_plan is not None:
            # Same connection / lock as the normal UPDATE, not a pre-read
            # followed by an unguarded single-item command.
            task, live = batch_review_task(key, row[0])
            check(live["revision"] == expected_plan["revision"] and
                  hashlib.sha256(row[0].encode("utf-8")).hexdigest() == expected_plan["body_sha256"],
                  "BATCH_TASK_CHANGED")
            check(batch_review_context(db) == expected_plan["context_sha256"], "BATCH_CONTEXT_CHANGED")
            batch_review_binding(db, source, expected_plan["project_identity"])
        else:
            task = json.loads(row[0])
        event = dict(action=action, note=note, at=datetime.now(timezone.utc).isoformat())
        if action == "evidence":
            if task["status"] != "approved":
                raise ReviewRequired("未审核或已暂停，不能登记材料")
            record = fingerprint(file)
            check(all(r["sha256"] != record["sha256"] for r in task["evidence"]), "同事项材料重复")
            event["sha256"] = record["sha256"]
            task["evidence"].append({**record, **event})
        else:
            target = {"pause": "paused", "approve": "approved"}[action]
            check(task["status"] != target, "重复状态")
            task["status"] = target
        task["history"].append(event)
        db.execute("UPDATE tasks SET body=? WHERE id=?", (dump(task), key))


def csv_out(path, records):
    with path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        for row in records:
            writer.writerow(["'" + str(v) if str(v).startswith(("=", "+", "-", "@")) else v
                             for v in row])


def export(root, out):
    tasks = snapshot(root)
    lines = ["# 非诉网核助手｜工作底稿", "",
             "全部未核，不等于查无。审核只针对拟查计划；材料仅登记，未验证真实性、适用性或覆盖范围。"]
    records = [["matter_id", "subject_id", "name", "status", "核查", "材料",
                "filename", "size", "sha256", "来源说明", "登记时间UTC"]]
    for key, t in tasks.items():
        s, m = t["subject"], t["matter"]
        base = [key, s["subject_id"], s["name"], t["status"], "未核"]
        for r in t["evidence"] or [None]:
            records.append(base + (["已登记待复核", r["filename"], r["size"], r["sha256"],
                                    r["note"], r["at"]] if r else ["缺失"] + [""] * 5))
        pct = (s["holding_pct"] + "%" if s["holding_pct"] else "未知") if s["role"] == "subsidiary" else "不适用"
        details = [f'{s["subject_id"]} {s["name"]}（{ROLES[s["role"]]}）所属：{s["parent_id"] or "—"} 持股：{pct}',
                   f'{m["project_type"]} {m["board"]} {m["start_date"]} 至 {m["end_date"]} {m["matter"]}',
                   "提示：" + "；".join(t["flags"]), "规则状态：" + t["plan"]["state"]]
        for rule in t["plan"]["suggestions"]:
            details.extend([f'若 {rule["trigger"]}：{rule["suggestion"]}', dump(rule)])
        details.extend(["审核和登记历史：" + dump(t["history"]),
                        "材料：" + (dump(t["evidence"]) if t["evidence"] else "缺失")])
        lines.extend(["", f'## {key} · {t["status"]} · 未核', "",
                      "<pre>" + html.escape("\n".join(details), quote=False) + "</pre>"])
    out.mkdir()
    csv_out(out / "evidence.csv", records)
    with (out / "workpaper.md").open("x", encoding="utf-8") as stream:
        stream.write("\n".join(lines) + "\n")


def demo(root):
    root.mkdir()
    subjects = root / "subjects.csv"
    matters = root / "matters.csv"
    sample = root / "sample.txt"
    people = [("I01", "issuer", "虚构甲发行人", "", ""),
              ("D01", "director", "虚构人员甲", "I01", ""),
              ("S01", "supervisor", "虚构人员甲", "I01", ""),
              ("E01", "executive", "虚构人员乙", "I01", ""),
              ("C01", "subsidiary", "虚构乙子公司", "I01", ""),
              ("C02", "subsidiary", "虚构丙子公司", "C01", "25")]
    items = ["安全生产", "任职核对", "任职核对", "任职核对", "许可核对", "处罚核对"]
    csv_out(subjects, [SUBJECTS, *people])
    csv_out(matters, [MATTERS] + [[f"M{i:02}", row[0], "IPO", "主板", "2024-01-01",
                                   "2025-12-31", items[i-1]] for i, row in enumerate(people, 1)])
    sample.write_text("虚构甲发行人 M01 演练占位材料，不是查询结果。\n", encoding="utf-8")
    initialize(root, subjects, matters, demo=True)
    update(root, "M01", "approve", "虚构演练：拟查安全生产")
    update(root, "M02", "pause", "虚构演练：同名待辨")
    update(root, "M01", "evidence", "虚构演练材料", sample)
    export(root, root / "report")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m lztcore workflow")
    commands = parser.add_subparsers(dest="action", required=True)
    for name, fields in {"demo": (), "recheck": ("id", "file"), "import": ("subjects", "matters"), "list": (),
                         "approve": ("id", "note"), "pause": ("id", "note"),
                         "evidence": ("id", "file", "note"), "export": ("out",)}.items():
        sub = commands.add_parser(name)
        sub.add_argument("root", type=Path)
        for field in fields:
            sub.add_argument(field, type=str if field in ("id", "note") else Path)
    try:
        args = parser.parse_args(argv)
        root = args.root
        if args.action == "demo":
            demo(root)
        elif args.action == "import":
            initialize(root, args.subjects, args.matters)
        elif args.action == "list":
            print(dump(snapshot(root)))
            return 0
        elif args.action == "recheck":
            recheck(root, args.id, args.file)
            return 0
        elif args.action == "export":
            export(root, args.out)
        else:
            update(root, args.id, args.action, args.note, getattr(args, "file", None))
        print(dump({"action": args.action, "directory": str(getattr(args, "out", root)), "verified": False}))
        return 0
    except SystemExit as exc:
        return exc.code
    except ReviewRequired as exc:
        print(exc, file=sys.stderr)
        return 3
    except (ValueError, OSError, sqlite3.Error, csv.Error, KeyError, TypeError) as exc:
        print(exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
