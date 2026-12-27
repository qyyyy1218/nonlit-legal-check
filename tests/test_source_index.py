import unittest
from lztcore.wide import validate_source, source_index

class Sources(unittest.TestCase):
    def test_optional_reported_source(self):
        value={"origin":"browser","source_url":"https://example.gov.cn/public?lang=zh","captured_at":"2026-12-27T15:30:00+08:00"}
        validate_source(value)
        validate_source({"origin":"browser"})
        for change in [
            {"captured_at":"2026-12-27"}, {"source_url":"https://127.0.0.1/a"},
            {"source_url":"https://user:pwd@example.gov.cn/a"},
            {"source_url":"https://example.gov.cn/a?token=secret"},
            {"source_url":"file:///C:/test"}, {"origin":"synthetic"}]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                validate_source(value|change)
        with self.assertRaises(ValueError):
            validate_source({"origin":"browser","source_url":"https://example.gov.cn"})
    def test_index_preserves_unprovided(self):
        r={"id":"M01","evidence":[{"path":"evidence/a.pdf","sha256":"a"*64,"pages":1,"bytes":100,"origin":"original"}]}
        i=source_index([r])
        self.assertEqual(i["source_validation"],"OPERATOR_REPORTED_ONLY")
        self.assertEqual(i["entries"][0]["metadata_state"],"NOT_PROVIDED")
        self.assertIsNone(i["entries"][0]["source_url"])
