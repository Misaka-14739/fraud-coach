import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import knowledge as kb


class CashSearchTests(unittest.TestCase):
    query = "有个人让我把钱取出来交给一个开车来接我的人，说办完之后给我两百块钱。"

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.db = root / "index.sqlite3"
        (root / "library").mkdir()
        (root / "library/examples.md").write_text(
            "# 养老投资\n老人要取出全部存款，网上认识的人推荐高息养老项目。\n"
            "# 兼职代收与现金交接\n全额取现交给陌生司机，承诺辛苦费。\n"
            "# 装修尾款\n验收后按合同付款。", encoding="utf8")
        self.sdk = Mock()
        self.sdk.embeddings.create.side_effect = lambda input, **kw: SimpleNamespace(data=[
            SimpleNamespace(index=i, embedding=[1,0]) for i in range(len(input))])
        kb.build(root,self.db,self.sdk)

    def test_local(self):
        for q in (self.query, "帮忙取钱送给司机，能拿佣金"):
            self.assertIn("兼职", kb.search(q,self.db)[0]["section"])

    def test_hybrid(self):
        self.assertIn("兼职", kb.search(self.query,self.db,self.sdk)[0]["section"])
        self.assertEqual(self.sdk.embeddings.create.call_args.kwargs["input"],[self.query])

    def test_controls(self):
        self.assertIn("个人",kb.query_terms("个人账户"))
        self.assertNotIn("交接",kb.query_terms("取现金交给装修师傅支付尾款"))
        self.assertEqual(kb.search("取现金交给装修师傅支付尾款",self.db)[0]["section"],"装修尾款")
        self.assertEqual(kb.search("取出全部存款投高息养老项目",self.db)[0]["section"],"养老投资")
