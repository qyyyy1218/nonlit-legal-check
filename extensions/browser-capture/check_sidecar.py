"""Read-only comparison of browser sidecar and explicitly selected PNG. Always review."""
import argparse, hashlib, json, os, re, stat, sys
from pathlib import Path
from urllib.parse import urlsplit

def need(ok,message):
    if not ok:raise ValueError(message)

def safe_file(raw):
    p=Path(raw)
    need(not str(p).startswith(("//","\\\\")) and ".." not in p.parts
         and ":" not in str(p)[len(p.drive):],"Local non-traversing path required")
    p=p.absolute()
    for part in (*reversed(p.parents),p):
        m=part.lstat()
        need(not stat.S_ISLNK(m.st_mode) and not getattr(m,"st_file_attributes",0)&0x400,
             "Symlink/reparse path refused")
    need(stat.S_ISREG(m.st_mode) and m.st_nlink==1,"Ordinary local file required")
    return p

def signature(m):
    return m.st_dev,m.st_ino,m.st_size,m.st_mtime_ns,m.st_ctime_ns

def read_local(raw,cap,as_json=True):
    p=safe_file(raw);before=signature(p.stat())
    need(0<before[2]<=cap,"File empty or exceeds limit")
    with p.open("rb") as f:
        opened=signature(os.fstat(f.fileno()))
        need(opened[:4]==before[:4],"File changed")
        data=f.read(before[2]+1)
        need(len(data)==before[2] and signature(os.fstat(f.fileno()))==opened,"File changed")
    need(signature(p.stat())==before,"File changed")
    if as_json:
        def unique(pairs):
            d=dict(pairs);need(len(d)==len(pairs),"Duplicate JSON key");return d
        obj=json.loads(data.decode("utf-8-sig"),object_pairs_hook=unique)
        return obj,hashlib.sha256(data).hexdigest()
    return data,hashlib.sha256(data).hexdigest()

def check(expected_path,sidecar_path,png=None):
    expected,eh=read_local(expected_path,16384)
    side,sh=read_local(sidecar_path,8*1024**2)
    need(type(expected) is dict and type(side) is dict,"Expected JSON objects")
    req={"matter_id","subject_id","name","category","start_date","end_date","site","run_id"}
    need(set(expected)==req or set(expected)==req|{"entity_identifier"},"Wrong expected fields")
    need(side["schema"]=="lzt-browser-viewport-sidecar-v1" and side["binding"]==expected
         and side["expected_sha256"]==eh,"Expected binding/hash mismatch")
    need(side["status"]=="CANDIDATE_PENDING_HUMAN_REVIEW" and side["verified"] is False
         and side["legal_conclusion"] is None,"Sidecar must be candidate review only")
    src=side["source"];host=expected["site"]
    need(re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}",host)
         and src["origin"]=="https://"+host and src["verified"] is False,"Source origin mismatch")
    if src["url"] is not None:
        u=urlsplit(src["url"])
        need(u.scheme=="https" and u.netloc==host and not u.query and not u.fragment
             and re.fullmatch(r"/[A-Za-z0-9._~/-]*",u.path) and "//" not in u.path
             and len(u.path)<=384 and not {".",".."}&set(u.path.split("/"))
             and not any(len(x)>64 or re.search(r"[0-9A-Za-z_-]{32,}|1[3-9]\d{9}|\d{17}[\dXx]|\d{15}|token|session(?:id)?|credential|password|secret|auth(?:entication)?|oauth|ticket|sso|login|api[-_]?key|bearer|jwt|@",x,re.I) for x in u.path.split("/"))
             and src["path_omitted"] is False,"Unsafe source path")
    else:
        need(src["path_omitted"] is True and src["source_state"]=="PATH_REDACTED_REVIEW","Missing source must stay redacted/review")
    obs=side["observation"]
    need(obs["scope_confirmed"] is True and obs["manual_observation_only"] is True and obs["verified"] is False,
         "Observation must be explicitly confirmed and remain unverified")
    table=side.get("table")
    if table is not None:
        need(table["complete"] is False and table["verified"] is False and 1<=len(table["rows"])<=12,
             "Table not a bounded candidate")
        rows=set()
        for row in table["rows"]:
            n=row["candidate_row"]
            need(type(n) is int and 1<=n<=12 and n not in rows and 1<=len(row["cells"])<=8,"Duplicate/invalid candidate row")
            rows.add(n);cols=set()
            for cell in row["cells"]:
                c=cell["column"];v=cell["text"]
                need(type(c) is int and 1<=c<=8 and c not in cols and (v is None or isinstance(v,str) and len(v)<=256),"Invalid candidate cell")
                cols.add(c)
    shot=side.get("screenshot")
    result={"state":"CANDIDATE_REVIEW_ONLY","verified":False,"legal_conclusion":None,
            "expected_sha256":eh,"sidecar_sha256":sh,"png_hash_match":None}
    if shot is not None:
        need(shot["kind"]=="VISIBLE_VIEWPORT_PNG_ONLY" and shot["complete"] is False and shot["verified"] is False,
             "Screenshot not a viewport candidate")
        need(re.fullmatch("[0-9a-f]{64}",shot["sha256"]) and type(shot["bytes"]) is int,"Screenshot metadata invalid")
        if png is None:
            result["reason"]="LOCAL_PNG_NOT_SELECTED"
        else:
            data,h=read_local(png,24*1024**2,False)
            need(data.startswith(b"\x89PNG\r\n\x1a\n") and data.endswith(b"IEND\xaeB\x60\x82"),"Not a completed PNG container")
            need(len(data)==shot["bytes"] and h==shot["sha256"],"Screenshot hash/bytes mismatch")
            result.update(reason="LOCAL_HASH_MATCH_ONLY",png_hash_match=True)
    else:
        need(png is None,"Sidecar does not declare this PNG")
        result["reason"]="NO_SCREENSHOT_DECLARED"
    return result

def main(argv=None):
    p=argparse.ArgumentParser()
    p.add_argument("expected",type=Path);p.add_argument("sidecar",type=Path);p.add_argument("--png",type=Path)
    a=p.parse_args(argv)
    try:
        result=check(a.expected,a.sidecar,a.png)
        print(json.dumps(result,sort_keys=True));return 3
    except (OSError,ValueError,KeyError,TypeError,RecursionError) as exc:
        print(json.dumps({"state":"INVALID","reason":str(exc),"verified":False}));return 2
if __name__=="__main__":
    sys.exit(main())

