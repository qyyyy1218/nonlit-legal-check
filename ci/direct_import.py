"""Explicit offline synthetic checks; no real website, no GUI, no secrets."""
import sys
import unittest
from pathlib import Path
sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parents[1]/'tests')]
names=['test_quick_import.QuickImportTests','test_generic_import.TestGenericImport','test_matrix_auto.AutoTests','test_round75_corporate_manual.CorporateTests.test_approved_role_strict_original_still_applies','test_round75_corporate_manual.CorporateTests.test_missing_parser_remains_unverified_candidate_only','test_display.DisplayTests']
suite=unittest.defaultTestLoader.loadTestsFromNames(names)
result=unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(0 if result.wasSuccessful() else 1)
