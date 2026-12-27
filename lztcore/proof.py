"""Offline comparison of an approved task and a single-site result manifest."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
from datetime import date, datetime
from math import ceil


class Invalid(ValueError):
    pass


def require(ok, code):
    if not ok:
        raise Invalid(code)


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate_key")
    return obj


def fields(obj, keys):
    require(type(obj) is dict and obj.keys() == set(keys.split()), "schema")


def matches(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def integer(value, low, high=10**9):
    return type(value) is int and low <= value <= high


def safe_path(raw):
    path = Path(raw)
    require(not str(path).startswith(("//", "\\\\")), "network_path")
    require(".." not in path.parts and ":" not in str(path)[len(path.drive):], "path")
    path = path.absolute()
    for item in (*reversed(path.parents), path):
        if os.name == "nt":
            reserved = os.path.isreserved(item.name) if hasattr(os.path, "isreserved") else item.is_reserved()
            require(not item.name.endswith((".", " ")) and not reserved, "path")
        meta = item.lstat()
        require(not stat.S_ISLNK(meta.st_mode) and
                not getattr(meta, "st_file_attributes", 0) & 0x400, "link")
    require(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1, "ordinary_file")
    return path


def signature(meta):
    return meta.st_dev, meta.st_ino, meta.st_size, meta.st_mtime_ns, meta.st_ctime_ns


def read(path, size=None):
    path = safe_path(path)
    before = signature(path.stat())
    if size is None:
        require(0 < before[2] <= 8 * 1024**2, "json_size")
    else:
        require(before[2] == size, "file_size")
    with path.open("rb") as stream:
        # Windows stat and fstat may expose different ctime semantics.
        opened = signature(os.fstat(stream.fileno()))
        require(opened[:4] == before[:4], "changed")
        if size is None:
            raw = stream.read(before[2] + 1)
            require(len(raw) == before[2], "changed")
            digest = hashlib.sha256(raw).hexdigest()
        else:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        require(signature(os.fstat(stream.fileno())) == opened, "changed")
    require(signature(path.stat()) == before, "changed")
    if size is not None:
        return digest
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique), digest


def day(value):
    require(matches(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value), "date")
    return date.fromisoformat(value)


USCC_ALPHABET="0123456789ABCDEFGHJKLMNPQRTUWXY"
USCC_WEIGHTS=(1,3,9,27,19,26,16,17,20,29,25,13,8,24,10,30,28)


def check_identifier(identifier,host):
    if host.endswith(".example"):
        require(matches(r"DEMO-[A-Za-z0-9_-]{1,64}",identifier),"demo_identifier")
        return
    require(matches(r"[0-9ABCDEFGHJKLMNPQRTUWXY]{18}",identifier),"entity_identifier")
    check=(31-sum(USCC_ALPHABET.index(c)*w for c,w in zip(identifier[:17],USCC_WEIGHTS))%31)%31
    require(identifier[-1]==USCC_ALPHABET[check],"entity_identifier_checksum")


def check_binding(task):
    require(type(task) is dict,"schema")
    fields(task, "matter_id subject_id name category start_date end_date site run_id"
           + (" entity_identifier" if "entity_identifier" in task else ""))
    for key in ("matter_id", "subject_id", "run_id"):
        require(matches(r"[A-Za-z0-9_-]{1,64}", task[key]), "id")
    for key in ("name", "category"):
        value = task[key]
        require(isinstance(value, str) and value.isprintable() and
                value == value.strip() and 0 < len(value) <= 256, "label")
    host = task["site"]
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    require(matches(rf"(?:{label}\.)+[a-z]{{2,63}}", host) and len(host) <= 253, "host")
    if "entity_identifier" in task:
        check_identifier(task["entity_identifier"],host)
    require(day(task["start_date"]) <= day(task["end_date"]), "period")


def check_origin(page, host):
    url = page["url"]
    require(matches("https://" + re.escape(host) + r"/[a-zA-Z0-9._~/-]*", url)
            and not set(url.split("/")).intersection({".", ".."})
            and "//" not in url[8:], "url")
    timestamp = page["captured_at"]
    require(matches(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
                    r"(?:\.[0-9]{1,6})?(?:Z|[+-](?:0[0-9]|1[0-3]):[0-5][0-9]|[+-]14:00)",
                    timestamp) and not timestamp.endswith("-00:00"), "time")
    return datetime.fromisoformat(timestamp)


def attachments(files, folder, names, hashes):
    require(type(files) is list and 1 <= len(files) <= 8, "files")
    for item in files:
        fields(item, "name bytes sha256")
        name, size, digest = item["name"], item["bytes"], item["sha256"]
        require(matches(r"[A-Za-z0-9_-]{1,96}\.(?:pdf|png|txt|html)", name)
                and not matches(r"(?i)(con|aux|prn|nul|com[0-9]|lpt[0-9])", name.split(".")[0]),
                "filename")
        require(integer(size, 1, 128 * 1024**2) and matches("[0-9a-f]{64}", digest), "metadata")
        require(name.lower() not in names and digest not in hashes, "duplicate_file")
        require(read(folder / name, size) == digest, "digest")
        names.add(name.lower())
        hashes.add(digest)


def verify(expected, result):
    task, task_hash = read(expected)
    check_binding(task)
    data, manifest_hash = read(result)
    require(type(data) is dict and data.get("binding") == task, "binding")
    info = dict(expected_sha256=task_hash, manifest_sha256=manifest_hash)
    state = data.get("state")
    if state in ("login", "captcha", "authorization", "rate_limit", "denied", "error", "unknown", "pending_generation"):
        fields(data, "binding state")
        return 3, dict(info, status="review", reason=state)
    fields(data, "binding state total page_size page_count pages")
    require(state in ("results", "zero"), "state")
    total, size, count, pages = (data[k] for k in ("total", "page_size", "page_count", "pages"))
    require(integer(total, 0) and (total == 0) == (state == "zero"), "total")
    require(integer(size, 1) and integer(count, 1) and count == max(1, ceil(total / size)), "count")
    require(type(pages) is list and 1 <= len(pages) <= count, "pages")
    ids, names, hashes = set(), set(), set()
    last = None
    for n, page in enumerate(pages, 1):
        fields(page, "number url captured_at records files")
        require(integer(page["number"], 1) and page["number"] == n, "sequence")
        stamp = check_origin(page, task["site"])
        require(last is None or stamp >= last, "time_order")
        last = stamp
        rows = page["records"]
        require(type(rows) is list and len(rows) == min(size, total - (n-1)*size), "row_count")
        for row in rows:
            fields(row, "id name category date" + (" entity_identifier" if "entity_identifier" in task else ""))
            require(matches("[A-Za-z0-9_-]{1,64}", row["id"]) and row["id"] not in ids, "row_id")
            ids.add(row["id"])
            require(row["name"] == task["name"], "subject")
            if "entity_identifier" in task:
                require(row["entity_identifier"]==task["entity_identifier"],"entity_identifier")
            require(row["category"] == task["category"], "category")
            require(day(task["start_date"]) <= day(row["date"]) <= day(task["end_date"]), "date_range")
        attachments(page["files"], Path(result).parent, names, hashes)
    info.update(pages=len(pages), page_count=count, records=len(ids), total=total, files=len(names))
    if not total or len(pages) < count:
        return 3, dict(info, status="review", reason="zero" if not total else "partial")
    return 0, dict(info, status="matched")


def main(argv):
    try:
        require(len(argv) == 3 and argv[0] == "check", "usage")
        code, payload = verify(*argv[1:])
    except Invalid as exc:
        code, payload = 2, dict(status="invalid", reason=str(exc))
    except (OSError, ValueError, OverflowError, RecursionError):
        code, payload = 2, dict(status="invalid", reason="file_or_format")
    print(json.dumps(payload, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
