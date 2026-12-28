import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import app
import knowledge as kb


class HybridTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("auth.identity", return_value={"id": "fixture", "role": "employee", "name": "test"}))
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "local").mkdir()
        (self.root / "local/test.md").write_text("# 甲\n借卡收款\n# 乙\n装修工程", encoding="utf8")
        self.db = self.root / "test.db"
        self.sdk = Mock()
        self.sdk.embeddings.create.side_effect = lambda input, **kw: SimpleNamespace(data=[
            SimpleNamespace(index=i, embedding=[0,1] if "装修" in txt else [1,0])
            for i,txt in enumerate(input)])
        self.enterContext(patch.dict(app.app.config, KB_DB=self.db))
        self.enterContext(patch.object(app, "client", self.sdk))
        self.web = app.app.test_client()

    def post(self, **kwargs):
        return self.web.post("/knowledge/search", json={"query":"代为过账", **kwargs},
                             headers={"Origin":"http://localhost"})

    def test_no_vectors(self):
        kb.build(self.root,self.db)
        self.assertEqual(self.post(hybrid=True).status_code,400)
        self.assertEqual(self.post(hybrid="false").status_code,400)
        self.sdk.embeddings.create.assert_not_called()

    def test_online_opt_in(self):
        kb.build(self.root,self.db,self.sdk)
        self.assertEqual(self.web.get("/knowledge/status").json,
                         dict(enabled=True, total=2, vectors=2))
        self.sdk.reset_mock()
        self.assertEqual(self.post().json,[])
        self.sdk.embeddings.create.assert_not_called()
        self.assertEqual(self.post(hybrid=True).json[0]["section"],"甲")
        self.sdk.embeddings.create.assert_called_once_with(model=kb.MODEL,input=["代为过账"],dimensions=512)

    def test_disabled(self):
        with patch.object(app,"client",None):
            self.assertFalse(self.web.get("/knowledge/status").json["enabled"])
            self.assertEqual(self.post(hybrid=True).status_code,503)

    def test_service_failure(self):
        kb.build(self.root,self.db,self.sdk)
        self.sdk.embeddings.create.side_effect = app.openai.OpenAIError("SECRET")
        response=self.post(hybrid=True)
        self.assertEqual(response.status_code,502)
        self.assertNotIn("SECRET",response.json["error"])
        self.assertEqual(self.post(query="装修").json[0]["section"],"乙")
        with self.assertRaises(app.openai.OpenAIError):
            kb.build(self.root,self.db,self.sdk)
        self.assertEqual(kb.index_status(self.db),(2,2))
