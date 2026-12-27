"""Proposed CI smoke entry, run from the repository root using Python -S -B -X utf8.

Only an explicit set of synthetic standard-library tests. An audit hook fails
unexpected Python socket or child-process use; it is a regression tripwire,
not an operating-system sandbox or proof about arbitrary code.
"""
from pathlib import Path
import sys
import unittest

ROOT=Path.cwd().resolve()
assert (ROOT/'pyproject.toml').is_file() and (ROOT/'lztcore/__init__.py').is_file(), 'Run from the source repository root'
assert sys.flags.no_site and sys.dont_write_bytecode, 'Run with python -S -B -X utf8'

def deny_io(event,args):
    if event.startswith('socket.') or event in {'subprocess.Popen','os.system','os.startfile','os.startfile/2','os.exec','os.posix_spawn','os.fork','os.forkpty'}:
        raise RuntimeError(f'Offline smoke forbids network and child process events: {event}')

sys.addaudithook(deny_io)
# Synthetic audit events test the tripwire without creating sockets/processes.
for event in ('socket.connect','socket.getaddrinfo','subprocess.Popen'):
    try:
        sys.audit(event)
    except RuntimeError as exc:
        assert event in str(exc)
    else:
        raise RuntimeError('Expected offline audit hook to reject '+event)
sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
from lztcore import __file__ as loaded
assert Path(loaded).resolve()==ROOT/'lztcore/__init__.py', 'Unexpected installed package'

NAMES=(
    'test_graph.GraphTests',
    'test_scope.ScopeTests',
    'test_source_index.Sources',
    'test_public_zero.Tests',
    'test_excel.TextWorkbook',
    'test_workflow.WorkflowTests',
    'test_batch_review.BatchTests.test_preview_read_only_and_every_field',
    'test_batch_review.BatchTests.test_explicit_selection_missing_duplicate_pending_only',
    'test_batch_review.BatchTests.test_success_normal_one_event_only_no_query',
    'test_batch_review.BatchTests.test_no_confirm_wrong_digest_changed_selection_or_note',
    'test_batch_review.BatchTests.test_cross_project_and_revisited_pending_revision',
    'test_batch_review.BatchTests.test_external_pause_mid_batch_stop_remaining',
    'test_batch_review.BatchTests.test_hidden_trigger_not_reviewed',
)
suite=unittest.defaultTestLoader.loadTestsFromNames(NAMES)
expected=32
assert suite.countTestCases()==expected, 'Unexpected smoke test inventory; explicitly review and update it'
summary=unittest.TextTestRunner(verbosity=2).run(suite)
sys.exit(0 if summary.wasSuccessful() and not summary.skipped and summary.testsRun==expected else 1)
