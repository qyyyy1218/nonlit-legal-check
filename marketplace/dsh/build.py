"""Stage the sole canonical skill as a DSH root-level bundle; no network or project data."""
import argparse, shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
SKILL=ROOT/"skills/nonlit-webcheck-agent"
DSH=ROOT/"marketplace/dsh"
FILES=("SKILL.md","references/compatibility.md","references/data-providers.md","references/evidence-pdf.md","references/ledger.md","references/quickstart.md","references/sites.md","references/v2.md","references/visual-interaction.md","scripts/doctor.py","scripts/evidence_footer.py","scripts/ledger.py","scripts/workpaper.py","integrations/playwright-mcp/README.md","integrations/playwright-mcp/provider.py","integrations/playwright-mcp/package-lock.json","integrations/playwright-mcp/package.json")
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    out=parser.parse_args().output.resolve()
    if out.exists(): raise FileExistsError("Use a new staging directory")
    out.mkdir(parents=True)
    for name in ("package.json","cordis.patch.yml"):
        shutil.copyfile(DSH/name,out/name)
    for name in ("LICENSE","NOTICE","README.md"):
        shutil.copyfile(ROOT/name,out/name)
    for name in FILES:
        to=out/"skills/nonlit-webcheck-agent"/name
        to.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(SKILL/name,to)
    print(out)
if __name__=="__main__": main()
