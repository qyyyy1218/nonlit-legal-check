"""Optional official Playwright MCP provider; no global configuration or installation."""
from __future__ import annotations
import argparse, json, os, queue, shutil, subprocess, sys, threading
from pathlib import Path

VERSION = "0.0.87"
BASE = Path(__file__).resolve().parent
HOME = Path.home()
RUNTIMES = HOME / ".codex" / "runtimes"

def discover():
    candidates = [BASE, RUNTIMES / "playwright-mcp"]
    if os.environ.get("NONLIT_PLAYWRIGHT_MCP_DIR"):
        candidates.insert(0, Path(os.environ["NONLIT_PLAYWRIGHT_MCP_DIR"]))
    node = shutil.which("node")
    local_nodes = sorted(RUNTIMES.glob("node-*-win-x64/node.exe"), reverse=True)
    if local_nodes:
        node = str(local_nodes[0])
    if not node:
        raise RuntimeError("Node.js 20+ not found")
    for p in candidates:
        pkg = p / "node_modules" / "@playwright" / "mcp"
        f = pkg / "package.json"
        if not f.is_file():
            continue
        meta = json.loads(f.read_text(encoding="utf-8-sig"))
        if meta.get("name") == "@playwright/mcp" and meta.get("version") == VERSION and (pkg/"cli.js").is_file():
            return node, pkg / "cli.js"
    raise RuntimeError("Pinned official @playwright/mcp missing; install locked dependency in this component only.")

def config():
    node, cli = discover()
    return {"command": node, "args": [str(cli), "--browser", "msedge", "--isolated", "--caps=vision,pdf"]}

def probe():
    c = config()
    # No browser tools are called; this validates only MCP initialization and advertised capabilities.
    proc = subprocess.Popen([c["command"], *c["args"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, cwd=str(BASE), text=True, encoding="utf-8",
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    results = queue.Queue()
    def reader():
        for line in proc.stdout:
            try:
                results.put(json.loads(line))
            except ValueError:
                continue
    threading.Thread(target=reader,daemon=True).start()
    def send(msg):
        proc.stdin.write(json.dumps({"jsonrpc":"2.0",**msg})+"\n")
        proc.stdin.flush()
    def receive(i):
        while True:
            r=results.get(timeout=10)
            if r.get("id")==i:
                if r.get("error"): raise RuntimeError(str(r["error"]))
                return r["result"]
    try:
        send({"id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"nonlit-provider-probe","version":"1.0"}}})
        init=receive(1)
        send({"method":"notifications/initialized"})
        send({"id":2,"method":"tools/list","params":{}})
        out=receive(2)
        names={t["name"] for t in out.get("tools",[])}
        checks={k: k in names for k in ("browser_snapshot","browser_take_screenshot","browser_click","browser_type","browser_mouse_click_xy","browser_mouse_drag_xy","browser_pdf_save")}
        return {"server":init.get("serverInfo"),"dependency":VERSION,"tool_count":len(names),"advertised":checks,"pointer_drag_advertised": any("drag" in n and "mouse" in n for n in names),"browser_action_tested":False}
    finally:
        if proc.stdin: proc.stdin.close()
        try: proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(timeout=5)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("mode",choices=["config","probe"])
    args=ap.parse_args()
    result={"mcpServers":{"nonlit-playwright":config()}} if args.mode=="config" else probe()
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=="__main__":
    try: main()
    except Exception as e:
        print(f"Provider unavailable: {e}",file=sys.stderr)
        sys.exit(1)
