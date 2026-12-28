"""Frozen launch/worker argument safety and no-console regression (synthetic only)."""
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from lztcore import runtime_process as p

class RuntimeProcessTests(unittest.TestCase):
    def test_source_arguments_unchanged(self):
        with patch.object(p,'is_frozen',return_value=False):
            args=p.cli_command('workflow','list',Path('synthetic'))
            self.assertEqual(args,[sys.executable,'-B','-X','utf8','-m','lztcore','workflow','list','synthetic'])
            self.assertEqual(p.process_options(),{})
            env={'TEST':'fictional'};self.assertEqual(p.process_options(env),{'env':env})
            self.assertEqual(p.probe_command('_intake-pdf-probe','fixed code','f.pdf'),[sys.executable,'-I','-X','utf8','-c','fixed code','f.pdf'])
    def test_frozen_precise_arguments_no_python_flags_or_code(self):
        with patch.object(p,'is_frozen',return_value=True),patch.object(p,'worker_path',return_value='fictional/lzt-worker.exe'):
            self.assertEqual(p.cli_command('workflow','list','A B'),['fictional/lzt-worker.exe','workflow','list','A B'])
            for mode in ('_intake-pdf-probe','_public-zero-pdf-probe'):
                self.assertEqual(p.probe_command(mode,'must-not-pass','synthetic.pdf'),['fictional/lzt-worker.exe',mode,'synthetic.pdf'])
            self.assertEqual(p.extract_command('not a real file'),['fictional/lzt-worker.exe','_technical-extract-worker'])
            self.assertEqual(p.mcp_host_example('--root','fictional'),{'command':'fictional/lzt-worker.exe','args':['mcp','serve','--root','fictional']})
    def test_no_arbitrary_mode(self):
        with self.assertRaises(ValueError):p.probe_command('-c','bad','synthetic.pdf')
    @unittest.skipUnless(sys.platform=='win32','Windows no-console option')
    def test_hidden_windows_worker_env_is_not_mutated(self):
        env={'LZT_TECH_REVIEW_WORKER_SESSION':'synthetic'}
        with patch.object(p,'is_frozen',return_value=True):
            opts=p.process_options(env)
            self.assertEqual(opts['creationflags'],subprocess.CREATE_NO_WINDOW)
            self.assertEqual(opts['env'],{**env,'PYINSTALLER_RESET_ENVIRONMENT':'1'})
            self.assertNotIn('PYINSTALLER_RESET_ENVIRONMENT',env)
    @unittest.skipUnless(sys.platform=='win32','Windows bundle paths')
    def test_missing_sibling_refused(self):
        with patch.object(p,'is_frozen',return_value=True),patch.object(sys,'executable',str(Path.cwd()/'fictional'/'main.exe')):
            with self.assertRaisesRegex(RuntimeError,'lzt-worker.exe'):p.worker_path()
