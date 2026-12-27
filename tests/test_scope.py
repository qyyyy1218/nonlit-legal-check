import json
import unittest
from unittest.mock import patch

from lztcore import scope


class ScopeTests(unittest.TestCase):
    def test_positive(self):
        data = scope.suggest("IPO", "发行人")
        self.assertTrue(data["suggestions"])
        self.assertIs(data["authorized"], False)
        self.assertIsNone(data["legal_conclusion"])

    def test_unknown(self):
        self.assertEqual(scope.suggest("IPO", "虚构角色")["state"], "UNMAPPED_REVIEW_REQUIRED")

    def test_pin(self):
        with patch.object(scope, "PIN", "0" * 64), self.assertRaises(ValueError):
            scope.catalog()

    def test_reject_invalid(self):
        first = scope.catalog()[0]
        for change in [{"source": "https://www.csrc.gov.cn.invalid/x"},
                       {"source": "http://www.csrc.gov.cn/x"}, {"article": ""},
                       {"checked_on": "2025-02-29"}, {"status": "APPROVED"},
                       {"extra": "x"}, {"id": "../bad"}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                scope.parse(json.dumps([{**first, **change}]).encode())

    def test_duplicate(self):
        r = scope.catalog()[0]
        with self.assertRaises(ValueError):
            scope.parse(json.dumps([r, r]).encode())
        with self.assertRaises(ValueError):
            scope.parse(b'[{"id":"A","id":"B"}]')

    def test_expanded_pending_rules_and_role_gates(self):
        rows=scope.catalog()
        self.assertEqual(len(rows),38)
        self.assertEqual(len({r["id"] for r in rows}),38)
        self.assertEqual(len([r for r in rows if r["project"] in ("IPO","再融资")]),16)
        self.assertTrue(all(r["status"]=="PENDING_REVIEW" for r in rows))
        for project in ("IPO","再融资"):
            for role in ("发行人","董事","监事","高级管理人员","子公司"):
                x=scope.suggest(project,role)
                self.assertEqual(x["state"],"PENDING_REVIEW")
                self.assertFalse(x["authorized"]);self.assertIsNone(x["legal_conclusion"])
                self.assertTrue(all((r["project"],r["role"])==(project,role) for r in x["suggestions"]))
        self.assertEqual(scope.suggest("股权激励","董事")["state"],"UNMAPPED_REVIEW_REQUIRED")
        self.assertIn("收入或者利润",next(r["suggestion"] for r in rows if r["id"]=="ipo_subsidiary_penalty_scope"))
        self.assertIn("收入和净利润",next(r["suggestion"] for r in rows if r["id"]=="refi_subsidiary_penalty_materiality"))
        self.assertIn("删除",next(r["suggestion"] for r in rows if r["id"]=="refi_supervisor_integrity_conditional"))

    def test_citation_domain_only_and_invalid_urls(self):
        valid=next(r for r in scope.catalog() if r["id"]=="ipo_certification_current")
        self.assertEqual(scope.parse(json.dumps([valid]).encode())[0]["id"],valid["id"])
        for url in ("https://www.samr.gov.cn.evil.example/x","https://user@www.samr.gov.cn/x","https://www.samr.gov.cn:443/x",
                    "https://www.samr.gov.cn/x?y=1","https://www.mohurd.gov.cn/x#y","https://www.samr.gov.cn/%2e%2e/x",
                    "https://www.samr.gov.cn/%5cfoo","https://www.mohurd.gov.cn/x%3fkey"):
            with self.subTest(url=url),self.assertRaises(ValueError):
                scope.parse(json.dumps([{**valid,"source":url}]).encode())
        for change in ({"project":"股权激励"},{"role":"任意角色"},{"status":"VALIDATED"}):
            with self.assertRaises(ValueError):scope.parse(json.dumps([{**valid,**change}]).encode())
        from lztcore import bridge
        self.assertTrue(all(row["auto_run"] is False for row in bridge.sites().values()))
