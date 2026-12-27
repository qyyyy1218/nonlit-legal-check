"""Crash-recoverable local reservation coordination for bridge preparations.
No business state, browser, or credential handling. Existing handoff/queue remain authoritative.
"""
from contextlib import contextmanager, closing
from datetime import datetime,timezone
from pathlib import Path
import json
import re
import sqlite3
import stat

from . import queueplan as queue, proof, handoff


class ReservationBlocked(Exception):
    pass


def check(ok,message):
    if not ok:
        raise ValueError(message)


def token(value):
    return isinstance(value,str) and re.fullmatch("[a-f0-9]{32}",value) is not None


def utc():
    return datetime.now(timezone.utc).isoformat()


def ordinary_dir(path):
    meta=path.lstat()
    check(stat.S_ISDIR(meta.st_mode) and not getattr(meta,"st_file_attributes",0)&0x400,
          "Reservation directory is not ordinary")
    return path


@contextmanager
def transaction(parent,project):
    """Hold a local SQLite lock over filesystem preparation / recovery."""
    ordinary_dir(parent)
    path=parent/"reservations.db"
    queue.checked_file(path,optional=True)
    for suffix in ("-journal","-wal","-shm"):
        queue.checked_file(parent/(path.name+suffix),optional=True)
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=rwc",uri=True,timeout=8)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE")
        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        check(tables in (set(),{"identity","reservations"}),"Unexpected reservation database")
        db.execute("CREATE TABLE IF NOT EXISTS identity(project TEXT PRIMARY KEY)")
        db.execute("""CREATE TABLE IF NOT EXISTS reservations(
          pause_id TEXT NOT NULL, run TEXT PRIMARY KEY, state TEXT NOT NULL,
          active INTEGER NOT NULL CHECK(active IN (0,1)), created TEXT NOT NULL, detail TEXT NOT NULL)""")
        db.execute("CREATE UNIQUE INDEX IF NOT EXISTS one_active_pause ON reservations(pause_id) WHERE active=1")
        db.execute("INSERT INTO identity SELECT ? WHERE NOT EXISTS(SELECT 1 FROM identity)",(str(project),))
        check(db.execute("SELECT project FROM identity").fetchall()==[(str(project),)],"Reservation project mismatch")
        yield db


def active(db,pause_id):
    check(token(pause_id),"Bad pause ticket")
    row=db.execute("SELECT run,state,detail FROM reservations WHERE pause_id=? AND active=1",(pause_id,)).fetchone()
    return dict(run=row[0],state=row[1],detail=row[2]) if row else None


def historic(db,pause_id):
    return bool(db.execute("SELECT 1 FROM reservations WHERE pause_id=? LIMIT 1",(pause_id,)).fetchone())


def insert(db,pause_id,run,state="RESERVED",detail="preparation reserved"):
    check(token(pause_id) and token(run),"Invalid reservation binding")
    db.execute("INSERT INTO reservations VALUES(?,?,?,1,?,?)",(pause_id,run,state,utc(),detail))


def mark(db,run,state,detail):
    check(token(run),"Invalid reservation run")
    cur=db.execute("UPDATE reservations SET state=?,active=?,detail=? WHERE run=? AND active=1",
        (state,0 if state=="RETIRED" else 1,detail,run))
    check(cur.rowcount==1,"Reservation no longer active")


def legacy(parent,pause_id):
    check(token(pause_id),"Bad pause ticket")
    path=parent/("pause-"+pause_id+".json")
    if not path.exists():
        return None
    data,_=proof.read(path)
    check(type(data) is dict and set(data)=={"run"} and token(data["run"]),"Legacy reservation invalid")
    return data["run"]


def import_legacy(db,parent,pause_id):
    if historic(db,pause_id):
        return
    run=legacy(parent,pause_id)
    if run:
        # Do not infer completeness from presence of a directory; recover validates.
        insert(db,pause_id,run,detail="legacy reservation; completeness not independently validated")


def status_of(parent,run):
    folder=ordinary_dir(parent/run)
    rc,state=handoff.run(type("Status",(),{"action":"status","directory":folder})())
    return state


def lookup(parent,project,pause_id):
    # Legacy projects remain usable without an implicit write on status.
    path=parent/"reservations.db"
    if not path.exists():
        old=legacy(parent,pause_id)
        return {"run":old,"state":"LEGACY"} if old else None
    queue.checked_file(path)
    for suffix in ("-journal","-wal","-shm"):
        queue.checked_file(parent/(path.name+suffix),optional=True)
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True,timeout=8)) as db:
        check(db.execute("SELECT project FROM identity").fetchall()==[(str(project),)],"Reservation project mismatch")
        row=active(db,pause_id)
        if row or historic(db,pause_id):
            return row
        old=legacy(parent,pause_id)
        return {"run":old,"state":"LEGACY"} if old else None


def reserve(parent,project,pause_id,run):
    with transaction(parent,project) as db:
        import_legacy(db,parent,pause_id)
        prior=active(db,pause_id)
        if prior:
            if prior["state"]=="READY":
                try:
                    previous=status_of(parent,prior["run"])
                except (OSError,ValueError,TypeError,KeyError,RecursionError):
                    raise ReservationBlocked("Existing reservation requires explicit bridge recover")
                if previous["state"] in ("EXPIRED","CANCELLED"):
                    mark(db,prior["run"],"RETIRED","closed handoff; prior directory retained")
                else:
                    raise ReservationBlocked("Handoff already waiting or returned; reuse, cancel or recover")
            else:
                raise ReservationBlocked("Preparation incomplete; run bridge recover with explicit confirmation")
        insert(db,pause_id,run)


@contextmanager
def writing(parent,project,pause_id,run):
    # Reservation was committed separately. A crash rolls back only READY; partial files remain.
    with transaction(parent,project) as db:
        current=active(db,pause_id)
        if not current or current["run"]!=run or current["state"]!="RESERVED":
            raise ReservationBlocked("Preparation no longer active")
        yield
        mark(db,run,"READY","all required local handoff files created")

