"""Fail closed on changed sources. Selection is not an authorization."""
from datetime import date
from hashlib import sha256
from importlib.resources import files
import json
import re
from . import project_roles as pr
from urllib.parse import urlsplit, unquote

PIN = "26b2754e5a47b8de3ea8c2cb01bd7dd3289e7cf244b8e64c5f4e1ea6039ddc64"
# Reference-domain allowlist only; never used by website execution, login or capture.
REFERENCE_HOSTS = frozenset(("www.csrc.gov.cn", "www.gov.cn", "www.samr.gov.cn", "www.mohurd.gov.cn"))
PROJECTS = frozenset(pr.PROJECT_TYPES)
ROLES = frozenset(pr.ROLE_LABELS.values())
KEYS = set("id project role trigger suggestion source article checked_on status".split())


def require(ok):
    if not ok:
        raise ValueError("Invalid review pack or input")


def unique(pairs):
    require(len(dict(pairs)) == len(pairs))
    return dict(pairs)


def parse(raw):
    rules = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)
    require(isinstance(rules, list) and 1 <= len(rules) <= 100)
    seen = set()
    for r in rules:
        require(isinstance(r, dict) and set(r) == KEYS)
        require(all(isinstance(v, str) and v.strip() == v and v and v.isprintable()
                    for v in r.values()))
        key = r["id"].casefold()
        require(re.fullmatch("[a-z][a-z0-9_-]{0,63}", key) and key not in seen)
        seen.add(key)
        require(r["project"] in PROJECTS and any(label == r["role"] and pr.allowed(r["project"], code) for code,label in pr.ROLE_LABELS.items()))
        u = urlsplit(r["source"])
        decoded=unquote(u.path)
        require(u.scheme == "https" and u.netloc in REFERENCE_HOSTS and u.username is None and u.password is None
                and u.path.startswith("/") and len(u.path) > 1 and not u.query
                and not u.fragment and "\\" not in u.path and " " not in u.path
                and decoded.isprintable() and not any(c in decoded for c in ("\\","?","#"))
                and not any(seg in (".","..") for seg in decoded.split("/")))
        require(date.fromisoformat(r["checked_on"]).isoformat() == r["checked_on"])
        require(r["status"] == "PENDING_REVIEW")
    return rules


def catalog():
    raw = files("lztcore").joinpath("scope.json").read_bytes()
    require(sha256(raw).hexdigest() == PIN)
    return parse(raw)


def suggest(project, role):
    require(all(isinstance(x, str) and x.strip() and x.isprintable() for x in (project, role)))
    selected = [r for r in catalog() if (r["project"], r["role"]) == (project, role)]
    return {"state": "PENDING_REVIEW" if selected else "UNMAPPED_REVIEW_REQUIRED",
            "suggestions": selected, "authorized": False, "legal_conclusion": None}
