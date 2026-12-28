"""Independent manual PDF candidates outside the pinned matrix project.

Only validated receipts for the current selected exact task are linked.
No evidence registration, status changes, auto export, or browser credentials.
"""
from pathlib import Path
import json,re
from . import credential_handoff as handoff

def candidate_root(project):
    p=Path(project).resolve(strict=True)
    return p.parent/(p.name+"-人工PDF候选")

def route_for(channel):
    matches=[key for key,r in handoff.ROUTES.items() if channel in r["aliases"]]
    return matches[0] if len(matches)==1 else None

def valid_receipts(project,task_id):
    root=candidate_root(project)
    if not root.is_dir() or root.is_symlink() or getattr(root.lstat(),"st_file_attributes",0)&0x400:return []
    outputs=[]
    for folder in sorted(root.iterdir()):
        if not folder.is_dir() or folder.is_symlink() or not re.fullmatch(re.escape(task_id)+r"-[0-9a-f]{12}",folder.name):continue
        try:
            f,_=handoff.normal_local_file(folder/"receipt.json")
            if f.stat().st_size>=100000:continue
            obj=json.loads(f.read_text(encoding="utf8"));b=handoff.Binding(**obj["binding"])
            if b.task_id!=task_id:continue
            receipt=handoff.verify_receipt(project,b,folder)
            outputs.append((folder,receipt))
        except Exception:continue
    return outputs
