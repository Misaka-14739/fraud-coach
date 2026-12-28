import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock
import app
import knowledge
import training
from rag_review import Advice, Citation, candidates


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("auth.identity", return_value={"id": "fixture", "role": "employee", "name": "test"}))
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root/"library").mkdir()
        (root/"library/test.md").write_text("# 新户大额取现\n询问现金去向和收款人关系。",encoding="utf8")
        db = root/"kb.db"
        self.sdk = Mock()
        self.sdk.embeddings.create.return_value.data = [SimpleNamespace(index=0,embedding=[1,0])]
        knowledge.build(root, db, self.sdk)
        self.sdk.reset_mock()
        self.enterContext(patch.dict(app.app.config, KB_DB=db, TRAINING_DB=root/"train.db"))
        self.enterContext(patch.object(app,"client",self.sdk))
        self.enterContext(app.app.app_context())
        training.g.user = {"id": "fixture"}
        training.save(dict(id="test",version=0,status="done",ai=True,i=0,
                           h=["取现","用途是什么","交给司机"],score=60,r={"summary":"原评分"}))
        self.parse=self.sdk.chat.completions.parse
        self.advice=Advice(turn=1,citations=[Citation(source_id=1,quote="询问现金去向和收款人关系",reason="核实关系有助于判断现金实际去向。")])
        self.parse.return_value.choices=[SimpleNamespace(message=SimpleNamespace(parsed=self.advice))]

    def post(self,version=1):
        return app.app.test_client().post("/sessions/test", headers={"Origin":"http://localhost"},
                                          json={"version":version,"action":"coach"})

    def test_saved_once(self):
        self.assertEqual(self.post().status_code,200)
        result=self.post(2).json
        self.assertEqual(result["score"],60)
        self.assertEqual(result["r"]["summary"],"原评分")
        self.assertTrue(result["r"]["coach"]["hybrid"])
        self.parse.assert_called_once()

    def test_invalid(self):
        for field, value in [("source_id",4),("turn",2),("quote","资料里没有出现的内容")]:
            target=self.advice if field=="turn" else self.advice.citations[0]
            old=getattr(target,field)
            setattr(target,field,value)
            self.assertEqual(self.post().status_code,422)
            setattr(target,field,old)
        self.assertEqual(training.load("test")["version"],1)

    def test_missing_index(self):
        with patch.dict(app.app.config,KB_DB=Path(app.app.config["KB_DB"]).with_name("missing")):
            self.assertEqual(self.post().status_code,503)
        self.parse.assert_not_called()

    def test_active(self):
        session=training.load("test")
        session["status"]="active"
        training.save(session)
        self.assertEqual(self.post(2).status_code,409)
        self.sdk.embeddings.create.assert_not_called()

    def test_priority_and_boundary(self):
        def hit(name,score):
            return dict(source=name,score=score,text="警方提示摘要｜切勿轻信陌生人。\n柜面练习（项目编写）｜对话示例")
        sim=hit("library/柜面演练.md",1)
        alert=hit("local/广州公安反诈风险提示（第五批）.md",0.98)
        first=candidates([sim,alert])[0]
        self.assertEqual(first["kind"],"警方提示摘要")
        self.assertNotIn("对话示例",first["text"])
        alert["score"]=0.5
        self.assertEqual(candidates([sim,alert])[0]["kind"],"模拟案例")

    def test_duplicate(self):
        self.advice.citations *= 2
        self.assertEqual(self.post().status_code,422)

    def test_upgrade(self):
        s=training.load("test")
        s["r"]["coach"]={"turn":1,"comment":"旧版"}
        training.save(s)
        self.post(2)
        self.parse.assert_not_called()
        resp=app.app.test_client().post("/sessions/test",headers={"Origin":"http://localhost"},
            json={"version":2,"action":"coach","upgrade":True})
        self.assertEqual(resp.json["r"]["legacy_coach"]["comment"],"旧版")
        self.assertEqual(len(resp.json["r"]["coach"]["citations"]),1)

    def test_two(self):
        hits=[dict(source="library/柜面演练.md",section="现金",chunk=1,text="询问现金去向和收款人关系",score=1),
              dict(source="local/其他.md",section="风险",chunk=1,text="不要将钱交给陌生人",score=.9)]
        self.advice.citations.append(Citation(source_id=2,quote=hits[1]["text"],reason="保护资金安全"))
        with patch.object(knowledge,"search",return_value=hits):
            result=self.post().json["r"]["coach"]
        self.assertEqual(len(result["citations"]),2)
        self.assertNotIn("rewrite",result)
