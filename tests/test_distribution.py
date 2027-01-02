import json, subprocess, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / 'skills/nonlit-webcheck-agent'
class DistributionTests(unittest.TestCase):
    def test_single_installable_skill(self):
        self.assertTrue((SKILL / 'SKILL.md').is_file())
        self.assertEqual(len(list(ROOT.glob('**/SKILL.md'))), 1)
        for name in ('.agents/plugins', 'plugins', 'packages', 'dist'):
            self.assertFalse((ROOT / name).exists(), name)
        self.assertIn('/tree/main/skills/nonlit-webcheck-agent', (ROOT/'README.md').read_text(encoding='utf-8'))
    def test_dsh_distribution_copies_canonical_files(self):
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)/'package'
            subprocess.run([sys.executable,str(ROOT/'marketplace/dsh/build.py'),'--output',str(out)],check=True,capture_output=True)
            package=json.loads((out/'package.json').read_text(encoding='utf-8'))
            self.assertEqual(package['name'],'dsh-nonlit-legal-check')
            self.assertEqual(package['version'],'0.2.2')
            paths=[p.relative_to(SKILL) for p in SKILL.rglob('*') if p.is_file() and '__pycache__' not in p.parts]
            self.assertEqual({str(p.relative_to(out/'skills/nonlit-webcheck-agent')) for p in (out/'skills/nonlit-webcheck-agent').rglob('*') if p.is_file()}, {str(p) for p in paths})
            for rel in paths: self.assertEqual((out/'skills/nonlit-webcheck-agent'/rel).read_bytes(),(SKILL/rel).read_bytes())
            self.assertFalse((out/'tests').exists())
if __name__=='__main__': unittest.main()
