"""Local, operator-attested handoff. No browser or network APIs."""
import argparse
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sys
import time


class Gate(Exception):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError


def parse(argv):
    p = Parser(add_help=False)
    commands = p.add_subparsers(dest="action", required=True)
    for action in ("start", "status", "resume", "cancel"):
        q = commands.add_parser(action, add_help=False)
        q.add_argument("directory", type=Path)
        if action in ("start", "resume"):
            for key in ("site", "subject", "task"):
                q.add_argument("--" + key, required=True)
        if action == "start":
            q.add_argument("--reason", choices=tuple(ACTIONS), required=True)
            q.add_argument("--ttl", type=int, default=900)
            q.add_argument("--demo", action="store_true")
            q.add_argument("--consent", action="store_true")
        if action == "resume":
            q.add_argument("--origin", required=True)
            q.add_argument("--confirm", action="store_true")
        q.allow_abbrev = False
    return p.parse_args(argv)


ACTIONS = {"login": "本人登录", "captcha": "本人完成页面验证",
           "corporate": "确认具备法人授权并按站点要求认证"}


def validate(s):
    site = s["site"]
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if len(site) > 261 or not re.fullmatch(
            rf"https://(?:{label}\.)+[a-z]{{2,63}}", site):
        raise ValueError
    if type(s["demo"]) is not bool or site.endswith(".example") != s["demo"]:
        raise ValueError
    if not all(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", s[k])
               for k in ("subject", "task")):
        raise ValueError
    if (s["reason"] not in ACTIONS or s["consent"] is not True
            or type(s["created"]) is not int or type(s["expires"]) is not int
            or not 30 <= s["expires"] - s["created"] <= 1800
            or not re.fullmatch("[0-9a-f]{32}", s["id"])):
        raise ValueError


def digest(s, code):
    binding = json.dumps(s, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256((binding + ":" + code).encode()).hexdigest()


def render(s, code):
    # Everything interpolated below is either fixed or constrained by validate().
    demo = s["demo"]
    link = ('<button id="open">模拟本人完成认证（离线）</button>' if demo else
            f'<a id="open" href="{s["site"]}/" target="_blank" '
            'rel="noopener noreferrer">本人打开已核准官网</a>')
    return f"""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>非诉网核助手 · 本机交接</title>
<style>body{{max-width:42rem;margin:6vh auto;padding:1rem;font:18px/1.7 sans-serif;color:#183345}}
button,a{{background:#075e59;color:white;padding:.7rem;border:none;font:inherit;cursor:pointer}}
button:disabled{{background:#687581}} output{{display:block;overflow-wrap:anywhere}}</style>
<h1>非诉网核助手 · {"合成演练" if demo else "本人操作"}</h1>
<p>主体 {s["subject"]} ｜ 事项 {s["task"]} ｜ {s["site"]}<br>交接 {s["id"]}</p>
<p>① {ACTIONS[s["reason"]]}。拒绝、限流或授权不足请停止。本站不接收密码或验证码。</p>
{link}
<p>② <label><input id="check" type="checkbox" disabled autocomplete="off">我已核对返回源、主体及任务，确认{"模拟" if demo else ""}认证已完成。</label></p>
<button id="give" disabled>明确交还此项</button>
<p>③ 仅将下方本地交接串交给本机 resume，勿填入官网。以 CLI 校验为准。</p>
<output id="out" aria-live="polite"></output>
<script>
const by = id => document.getElementById(id);
const check = by("check"), give = by("give"), out = by("out");
let opened = false, done = false;
function update() {{
 const expired = Date.now() >= {s["expires"]}000;
 check.disabled = !opened || expired || done;
 give.disabled = check.disabled || !check.checked;
 if (expired) out.textContent = "已到期，请重新授权";
 return !expired;
}}
by("open").onclick = () => {{
 if (!update() || done) return false;
 opened = true; check.checked = false; update(); return true;
}};
check.onchange = update;
give.onclick = () => {{
 if (update() && !give.disabled) {{
   done = true; out.textContent = "{code}"; update();
 }}
}};
update();
</script></html>"""


def write(path, data):
    with path.open("x", encoding="utf-8") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def start(a):
    if not a.consent:
        raise Gate("CONSENT_REQUIRED")
    now = int(time.time())
    s = dict(site=a.site, subject=a.subject, task=a.task, reason=a.reason,
             demo=a.demo, consent=True, id=secrets.token_hex(16),
             created=now, expires=now + a.ttl)
    validate(s)
    code = secrets.token_hex(16)
    a.directory.mkdir(mode=0o700)
    write(a.directory / "open.html", render(s, code))
    write(a.directory / "state.json", json.dumps(dict(s, proof=digest(s, code))))
    return 0, dict(s, state="WAITING", page="open.html")


def read(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 4096:
        raise ValueError
    obj = json.loads(path.read_text(encoding="utf-8"))
    if type(obj) is not dict:
        raise ValueError
    return obj


def run(a):
    if a.action == "start":
        return start(a)
    root = a.directory
    if root.is_symlink():
        raise ValueError
    s = read(root / "state.json")
    proof = s.pop("proof")
    if set(s) != set("site subject task reason demo consent id created expires".split()):
        raise ValueError
    validate(s)
    if not re.fullmatch("[0-9a-f]{64}", proof):
        raise ValueError
    marker = root / "decision.json"
    if marker.exists():
        if a.action != "status":
            raise Gate("ALREADY_CLOSED")
        decision = read(marker)
        if (decision["id"] != s["id"] or decision["state"] not in
                ("RETURNED", "CANCELLED") or type(decision["at"]) is not int
                or not s["created"] <= decision["at"] < s["expires"]
                or decision["binding"] != digest(s, proof)):
            raise ValueError
        state = decision["state"]
        return (0 if state == "RETURNED" else 3), dict(s, state=state, at=decision["at"])
    now = int(time.time())
    if not s["created"] <= now < s["expires"]:
        return 3, dict(s, state="EXPIRED")
    if a.action == "status":
        return 3, dict(s, state="WAITING")
    state = "CANCELLED"
    if a.action == "resume":
        if not a.confirm:
            raise Gate("CONFIRM_REQUIRED")
        if a.origin != s["site"] or a.site != s["site"]:
            raise Gate("ORIGIN_MISMATCH")
        if (a.subject, a.task) != (s["subject"], s["task"]):
            raise Gate("BINDING_MISMATCH")
        if sys.stdin.isatty():
            print("仅输入本地交接串（不是网站验证码）：", file=sys.stderr)
        code = sys.stdin.readline(35).rstrip("\r\n")
        if not re.fullmatch("[0-9a-f]{32}", code) or not hmac.compare_digest(
                digest(s, code), proof):
            raise Gate("INVALID_HANDOFF")
        state = "RETURNED"
    # Recheck after blocking stdin. Exclusive creation arbitrates simultaneous returns.
    now = int(time.time())
    if not s["created"] <= now < s["expires"]:
        return 3, dict(s, state="EXPIRED")
    try:
        write(marker, json.dumps(dict(id=s["id"], state=state, at=now,
                                      binding=digest(s, proof))))
    except FileExistsError:
        raise Gate("ALREADY_CLOSED") from None
    return 0, dict(s, state=state, at=now)


def main(argv=None):
    try:
        rc, result = run(parse(argv))
    except Gate as exc:
        rc, result = 3, {"error": str(exc)}
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        rc, result = 2, {"error": "INPUT_OR_STORAGE"}
    print(json.dumps(result, sort_keys=True))
    return rc


if __name__ == "__main__":
    sys.exit(main())
