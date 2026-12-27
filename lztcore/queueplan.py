"""Offline site queue for local a3 workflow projects. No worker or network."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import stat
import sys
from uuid import uuid4


STEPS = {
    "start": "核对主体 ID、事项、期间与站点授权，再手动打开官方页面",
    "opened": "确认页面、身份和权限；核实未提交后才可手动提交一次",
    "submitted": "找回同次结果，禁止自动重提；核对主体、类别、日期、页数和覆盖范围",
    "captured": "核对同次 URL、时间、截图和 PDF，按 workflow evidence 登记并 recheck",
    "handed_off": "交接待复核：检查原件、来源、分页和缺口，不能据此认定查无",
}
STOPS = {
    "pending_generation": "报告已提交待生成，勿重复申领；按官方预计时间核对原请求后恢复",
    "login": "本人在官方页面正常登录，核对身份和当前任务",
    "captcha": "本人在官方页面正常完成验证，不能代答或绕过",
    "authority": "取得合法法人授权并核实代表主体和权限范围",
    "limited": "停止访问，待官方限制解除并确认允许继续",
    "denied": "停止访问，仅在官方明确恢复访问许可后继续",
    "failed": "人工定位故障并确认原请求状态，禁止自动重试",
}
ID = r"[A-Za-z0-9_-]{1,64}"
SITE = r"[a-z][a-z0-9_-]{0,63}"


class Blocked(Exception):
    """Human action or an existing reservation prevents this change."""


def require(ok, message="项目格式或参数错误"):
    if not ok:
        raise ValueError(message)


def gate(ok, message):
    if not ok:
        raise Blocked(message)


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False,
                                     allow_nan=False).encode()).hexdigest()


def read_task(key, body):
    t = json.loads(body)
    subject, matter = t["subject"], t["matter"]
    require(re.fullmatch(ID, key) and matter["matter_id"] == key)
    require(subject["subject_id"] == matter["subject_id"] and
            re.fullmatch(ID, subject["subject_id"]))
    require(all(isinstance(x, str) and x.strip() and x.isprintable()
                for x in (subject["name"], matter["matter"], matter["start_date"],
                          matter["end_date"], matter["board"], matter["project_type"])))
    require(isinstance(t["flags"], list) and isinstance(t["plan"], dict)
            and isinstance(t["history"], list) and isinstance(t["evidence"], list))
    review, status = [], "pending"
    for event in t["history"]:
        action = event["action"]
        require(event["at"] and event["note"])
        if action == "evidence":
            require(status == "approved")
            continue
        status = {"approve": "approved", "pause": "paused"}[action]
        review.append(event)
    require(status == t["status"], "审核状态和历史不一致")
    # Evidence registration does not revoke a plan. Reapproval does, even after ABA.
    revision = digest([subject, matter, t["flags"], t["plan"], review])
    return dict(matter_id=key, subject_id=subject["subject_id"], name=subject["name"],
                role=subject["role"], matter=matter["matter"], board=matter["board"],
                project_type=matter["project_type"], start_date=matter["start_date"],
                end_date=matter["end_date"], flags=t["flags"], review=status,
                revision=revision, registrations=len(t["evidence"]))


def checked_file(path, optional=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        if optional:
            return False
        raise
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and
            not (getattr(info, "st_file_attributes", 0) & 1024), "拒绝链接或非普通文件")
    return True


def setup(db, source, create):
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("ATTACH DATABASE ? AS wf", (source.as_uri() + "?mode=ro",))
    # Serialize writers before schema reads: upgrading two deferred snapshots
    # can return SQLITE_BUSY immediately despite a busy timeout.
    db.execute("BEGIN IMMEDIATE" if create else "BEGIN")
    tables = {r[0] for r in db.execute("SELECT name FROM main.sqlite_master WHERE type='table'")}
    expected = {"binding", "jobs", "stops", "events"}
    require(tables == expected or (create and not tables), "不是本工具的队列或队列表不全")
    if create:
        db.execute("CREATE TABLE IF NOT EXISTS binding(project TEXT PRIMARY KEY)")
        db.execute("""CREATE TABLE IF NOT EXISTS jobs(
            site TEXT, matter TEXT, revision TEXT, step TEXT, claim TEXT,
            PRIMARY KEY(site,matter))""")
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS active ON jobs(site) WHERE claim IS NOT NULL")
        db.execute("CREATE TABLE IF NOT EXISTS stops(site TEXT PRIMARY KEY, reason TEXT, ticket TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS events(ticket TEXT PRIMARY KEY, body TEXT)")
    # Acquire the queue writer lock before reading the a3 snapshot. With a3's
    # rollback journal the shared source lock then lasts through our commit.
    info = source.stat()
    identity = digest([str(source), info.st_dev, info.st_ino])
    if create:
        db.execute("INSERT INTO binding SELECT ? WHERE NOT EXISTS(SELECT 1 FROM binding)", (identity,))
    require(db.execute("SELECT project FROM binding").fetchall() == [(identity,)],
            "项目绑定不符，禁止移用旧队列")
    require(db.execute("PRAGMA wf.journal_mode").fetchone()[0] in ("delete", "truncate", "persist"),
            "仅支持 a3 本地回滚日志数据库")
    require(db.execute("SELECT type FROM wf.sqlite_master WHERE name='tasks'").fetchone() == ("table",))
    tasks = {k: read_task(k, body) for k, body in db.execute("SELECT id,body FROM wf.tasks ORDER BY id")}
    require(tasks, "项目为空")
    return tasks


def snapshot(db, tasks, root):
    sites = {}
    assigned = set()
    for site, key, revision, step, claim in db.execute(
            "SELECT site,matter,revision,step,claim FROM jobs ORDER BY site,rowid"):
        t = tasks[key]
        assigned.add(key)
        group = sites.setdefault(site, dict(jobs=[], active=None, pause=None))
        state = ("review" if t["review"] != "approved" else
                 "stale" if revision != t["revision"] else
                 "handed_off" if step == "handed_off" else
                 "claimed" if claim else "ready")
        job = dict(t, state=state, step=step, claim_id=claim, bound_revision=revision)
        if state == "claimed":
            group["active"] = key
        group["jobs"].append(job)
    for site, reason, ticket in db.execute("SELECT site,reason,ticket FROM stops"):
        sites[site]["pause"] = dict(reason=reason, pause_id=ticket, next=STOPS[reason])
    for site, group in sites.items():
        if group["pause"]:
            group["pause"]["argv"] = ["resume", str(root), site, group["pause"]["pause_id"]]
        for job in group["jobs"]:
            state = job["state"]
            key = job["matter_id"]
            if state == "review":
                job["next"] = "停止；在 workflow 复核主体、期间和条件，审核通过后 refresh"
            elif state == "stale":
                job["next"] = "旧认领失效；核对新版审核及旧断点后 refresh --confirmed"
                job["argv"] = ["refresh", str(root), site, key]
            elif state == "handed_off":
                job["next"] = STEPS["handed_off"]
            elif group["pause"]:
                job.update(state="blocked", next=group["pause"]["next"] + "；再 resume --confirmed")
            elif state == "ready" and group["active"]:
                job.update(state="waiting", next="等待同站已认领事项交接或释放")
            else:
                job["next"] = ("先 claim；" if state == "ready" else "") + STEPS[job["step"]]
                if state == "ready":
                    job["argv"] = ["claim", str(root), site, key]
                else:
                    following = list(STEPS)[list(STEPS).index(job["step"]) + 1]
                    job["argv"] = ["checkpoint", str(root), site, job["claim_id"], following]
    unassigned = [dict(t, next="人工选择适用站点 add" if t["review"] == "approved"
                       else "先在 workflow 复核同名、触发条件及期间并决定是否审核通过")
                  for k, t in tasks.items() if k not in assigned]
    return dict(sites=sites, unassigned=unassigned)


def change(db, tasks, view, a):
    site, action, ticket = a.site, a.action, uuid4().hex
    group = view["sites"].get(site, dict(jobs=[], active=None, pause=None))
    jobs = group["jobs"]
    key = getattr(a, "matter", None)
    job = (group["by_key"].get(key) if "by_key" in group else
           next((j for j in jobs if j["matter_id"] == key), None))
    event = dict(action=action, site=site, event_id=ticket,
                 at=datetime.now(timezone.utc).isoformat())
    if action == "resume":
        stop = group["pause"]
        gate(stop and stop["pause_id"] == a.pause_id and a.confirmed, "需本站当前暂停标识与人工确认")
        db.execute("DELETE FROM stops WHERE site=?", (site,))
        event.update(stop, confirmed=True)
    elif action in ("add", "refresh"):
        require(key in tasks, "未知事项")
        gate(tasks[key]["review"] == "approved", "尚未审核通过或已暂停")
        rev = tasks[key]["revision"]
        if action == "add":
            if job:
                gate(job["bound_revision"] == rev, "审核已变化，须 refresh")
                return dict(action=action, site=site, matter_id=key, unchanged=True, state=job["state"])
            db.execute("INSERT INTO jobs VALUES(?,?,?,'start',NULL)", (site, key, rev))
        else:
            gate(job and job["state"] == "stale" and a.confirmed, "仅可人工确认重新绑定过期事项")
            event.update(previous_revision=job["bound_revision"], previous_step=job["step"],
                         previous_claim=job["claim_id"], confirmed=True)
            db.execute("UPDATE jobs SET revision=?,step='start',claim=NULL WHERE site=? AND matter=?",
                       (rev, site, key))
    elif action == "claim":
        gate(not group["pause"] and not group["active"], "本站已暂停或已有有效认领")
        if key is None:
            job = next((j for j in jobs if j["state"] == "ready"), None)
        else:
            require(job, "本站无此事项")
        gate(job and job["state"] == "ready", "无可认领事项，请 list 查看具体动作")
        key = job["matter_id"]
        # Invalidate obsolete reservations without reviving revoked work.
        db.execute("UPDATE jobs SET claim=NULL WHERE site=? AND claim IS NOT NULL", (site,))
        db.execute("UPDATE jobs SET claim=? WHERE site=? AND matter=?", (ticket, site, key))
        event.update(claim_id=ticket, step=job["step"], next=STEPS[job["step"]],
                     subject_id=job["subject_id"], name=job["name"], flags=job["flags"],
                     matter=job["matter"], start_date=job["start_date"], end_date=job["end_date"])
    else:
        job = next((j for j in jobs if j["claim_id"] == a.claim_id), None)
        gate(job and job["state"] == "claimed" and not group["pause"], "认领已失效或站点不符，请 list")
        key, step, claim = job["matter_id"], job["step"], None
        event.update(claim_id=a.claim_id, step=step)
        if action == "pause":
            db.execute("INSERT INTO stops VALUES(?,?,?)", (site, a.reason, ticket))
            event.update(reason=a.reason, pause_id=ticket, next=STOPS[a.reason])
        elif action == "checkpoint":
            gate(list(STEPS).index(a.step) == list(STEPS).index(step) + 1, "不可跳步、回退或重复断点")
            step = a.step
            claim = a.claim_id if step != "handed_off" else None
            event.update(step=step, next=STEPS[step])
        db.execute("UPDATE jobs SET step=?,claim=? WHERE site=? AND matter=?", (step, claim, site, key))
    if key:
        event.update(matter_id=key, revision=tasks[key]["revision"])
    db.execute("INSERT INTO events VALUES(?,?)", (ticket, json.dumps(event, ensure_ascii=False)))
    return event


def batch(db, tasks, view, a):
    require(len(a.matters) == len(set(a.matters)) and all(k in tasks for k in a.matters),
            "批量事项重复或不存在")
    results, blocked = [], []
    group = view["sites"].get(a.site)
    if group:
        group["by_key"] = {j["matter_id"]: j for j in group["jobs"]}
    for key in a.matters:
        item = argparse.Namespace(action="add", site=a.site, matter=key)
        try:
            results.append(change(db, tasks, view, item))
        except Blocked as exc:
            blocked.append(dict(matter_id=key, reason=str(exc), review=tasks[key]["review"]))
    return dict(action="batch", site=a.site, results=results, blocked=blocked)


def run(a):
    require(not str(a.root).startswith(("//", "\\\\")), "仅限本地项目")
    root = a.root.resolve(strict=True)
    source, side = root / "workflow.db", root / "queueplan.db"
    checked_file(source)
    exists = checked_file(side, optional=True)
    for suffix in ("-journal", "-wal", "-shm"):
        checked_file(root / ("queueplan.db" + suffix), optional=True)
    readonly = a.action in ("list", "history")
    require(exists or readonly or a.action in ("add", "batch"), "尚未建队，请先 add")
    if not exists and not readonly:
        # A denied first add must not leave an empty SQLite file blocking list.
        with closing(sqlite3.connect(":memory:", uri=True)) as probe, probe:
            tasks = setup(probe, source, True)
            if a.action == "batch":
                require(set(a.matters) <= tasks.keys(), "未知事项")
                if all(tasks[k]["review"] != "approved" for k in a.matters):
                    return batch(probe, tasks, {"sites": {}}, a)
            else:
                task = tasks.get(a.matter)
                require(task, "未知事项")
                gate(task["review"] == "approved", "尚未审核通过或已暂停")
    uri = ":memory:" if readonly and not exists else side.as_uri() + ("?mode=ro" if readonly else "?mode=rwc")
    with closing(sqlite3.connect(uri, uri=True, timeout=4)) as db, db:
        tasks = setup(db, source, not readonly or not exists)
        if a.action == "history":
            return dict(events=[json.loads(row[0]) for row in db.execute("SELECT body FROM events ORDER BY rowid")])
        view = snapshot(db, tasks, root)
        if readonly:
            return view
        if a.action == "batch":
            return batch(db, tasks, view, a)
        try:
            return change(db, tasks, view, a)
        except Blocked:
            # A review may have changed between preflight and the locked read.
            if a.action == "add" and not exists:
                db.commit()  # only initialized schema, no job/event was inserted
            raise


def main(argv=None):
    parser = argparse.ArgumentParser(prog="queueplan", allow_abbrev=False)
    commands = parser.add_subparsers(dest="action", required=True)
    for action, args in {"list": "", "history": "", "add": "matter site", "claim": "site matter?",
                         "checkpoint": "site claim_id step", "pause": "site claim_id reason",
                         "resume": "site pause_id", "release": "site claim_id", "refresh": "site matter",
                         "batch": "site matters"}.items():
        sub = commands.add_parser(action, allow_abbrev=False)
        sub.add_argument("root", type=Path)
        for field in args.split():
            opts = {"nargs": "?"} if field.endswith("?") else {}
            if field == "matters":
                opts["nargs"] = "+"
            if field in ("step", "reason"):
                opts["choices"] = list(STEPS)[1:] if field == "step" else list(STOPS)
            sub.add_argument(field.rstrip("?"), **opts)
        if action in ("resume", "refresh"):
            sub.add_argument("--confirmed", action="store_true")
    try:
        a = parser.parse_args(argv)
        if a.action == "batch":
            require(len(a.matters) == len(set(a.matters)) and
                    all(re.fullmatch(ID, k) for k in a.matters), "事项 ID 格式错误或重复")
        require(re.fullmatch(SITE, getattr(a, "site", "local")), "站点须为小写 ASCII 代号")
        if getattr(a, "matter", None) is not None:
            require(re.fullmatch(ID, a.matter), "事项 ID 格式错误")
        result = run(a)
        print(json.dumps(dict(result, verified=False), ensure_ascii=False))
        return 3 if result.get("blocked") else 0
    except SystemExit as exc:
        return exc.code
    except Blocked as exc:
        print(exc, file=sys.stderr)
        return 3
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, RecursionError) as exc:
        detail = getattr(exc, "sqlite_errorname", type(exc).__name__)
        print(str(exc) if isinstance(exc, ValueError) else f"项目、队列或文件异常，请检查并保留现场 ({detail})", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
