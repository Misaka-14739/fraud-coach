import json
import unittest
from pathlib import Path
from unittest.mock import patch

import app
import knowledge
import test_case_admin as drafts
from test_case_admin import API, HEAD
from test_case_generation import fake_client
from test_trial import dynamic_reply


EVALUATION = dict(hits=[dict(code="fact0", turn=1, note="询问用途")],
                  summary="已回应", good="有询问", issue="继续核实", rewrite="请问用途？", coaching=["继续核查"])


class PublishedTests(unittest.TestCase):
    def setUp(self):
        drafts.DraftTests.setUp(self)
        self.answer = dynamic_reply("取四万元买车。", disclosed=True)
        self.calls = []
        client = fake_client(self.answer, self.calls)
        self.addCleanup(client.close)
        self.enterContext(patch.object(app, "client", client))
        self.scene = dict(title="新开户客户申请取现", business="取现", brief="客户要求取现", opening="我来取钱",
                          background="模拟客户背景", clues="隐藏线索", statement="到账五万元",
                          goals="核实取现用途与资金来源")
        source = dict(title="后台标题", text="内部原文", analysis="内部分析", scenes=[self.scene], fiction="取四万元买车")
        self.cid = self.admin.post(API,json=source,headers=HEAD).json["id"]
        self.url = API+"/"+self.cid
        self.admin.post(self.url+"/approve",json=dict(version=1),headers=HEAD)
        self.data = dict(sceneId=self.cid,sceneVersion=2,ai=True,persona="平和",level="中级")

    def publish(self):
        return self.admin.post(self.url+"/publish",json=dict(version=2,event=0),headers=HEAD).json

    def create(self, status=200, **changes):
        r = self.staff.post("/sessions",json={**self.data,**changes},headers=HEAD)
        self.assertEqual(r.status_code,status,r.json)
        return r.json

    def act(self, s, action, text="", code=200):
        r = self.staff.post("/sessions/"+s["id"],headers=HEAD,json=dict(action=action,version=s["version"],text=text))
        self.assertEqual(r.status_code,code,r.json)
        return r.json

    def test_permissions_and_stale_cards(self):
        self.create(409)
        self.publish()
        self.create(409,sceneVersion=1)
        self.create(400,i=0)
        self.create(400,role={})
        self.create(400,level="其他")
        with patch.object(app,"client",None):
            self.create(409,ai=False)
        s = self.create()
        self.assertEqual(self.admin.get("/sessions/"+s["id"]).status_code,404)
        self.assertEqual(self.admin.get("/sessions").json,[])
        for field in ("内部原文","内部分析","隐藏线索","取四万元","到账五万元","核实取现用途","模拟客户背景"):
            self.assertNotIn(field,str(s))

    def test_versioned_profile(self):
        profile=dict(salutation=dict(value="林某",origin="原文",visible=True),
                     occupation=dict(value="教师",origin="虚构"))
        def save(version):
            return self.admin.patch(self.url,json=dict(version=version,profile=profile,fiction=""),headers=HEAD)
        self.assertEqual(save(2).status_code,422)
        profile["salutation"]["origin"]="虚构"
        self.assertFalse(save(2).json["reviewed"])
        def post(endpoint,version,**data):
            return self.admin.post(self.url+"/"+endpoint,json=dict(version=version,**data),headers=HEAD)
        self.assertEqual(post("publish",3,event=0).status_code,409)
        self.assertEqual(post("trial",3,action="start").status_code,409)
        self.assertTrue(post("approve",3).json["reviewed"])
        self.assertEqual(post("trial",4,action="start").json["customer"],"林某")
        self.assertEqual(post("publish",4,event=0).status_code,200)
        session=self.create(sceneVersion=4)
        self.assertEqual(session["brief"][3],"林某")
        self.assertNotIn("教师",str(session))
        paused=self.act(session,"pause")
        profile["salutation"]["value"]="张某"
        self.assertFalse(save(4).json["reviewed"])
        self.assertEqual(self.staff.get("/sessions/"+paused["id"]).json["brief"][3],"林某")

    def test_levels(self):
        self.publish()
        self.assertIn("提示",self.create(level="初级")["brief"][4])
        self.assertIn("独立核查",self.create(level="高级")["brief"][4])
        self.assertEqual(self.create(level="经典",persona="谨慎")["brief"][4],self.scene["brief"])

    def test_version_isolation(self):
        live = self.publish()
        s = self.create()
        scene = dict(self.scene,opening="新版开场",statement="")
        self.admin.patch(self.url,json=dict(version=2,scenes=[scene],fiction=""),headers=HEAD)
        self.assertEqual(self.create()["h"],["我来取钱"])
        new = self.admin.post(self.url+"/publish",json=dict(version=3,event=live["event"]),headers=HEAD).json
        self.create(409)
        latest = self.create(sceneVersion=3)
        self.assertEqual(latest["h"],["新版开场"])
        self.assertFalse(latest["hasFlow"])
        self.act(latest,"flow",code=400)
        self.admin.post(self.url+"/withdraw",json=dict(version=3,event=new["event"]),headers=HEAD)
        self.create(409,sceneVersion=3)
        s = self.act(s,"pause")
        s = self.act(s,"flow")
        self.assertEqual(s["statement"],"到账五万元")
        s = self.act(s,"send","请问取多少？")
        self.assertEqual(s["status"],"active")
        self.assertEqual(s["sceneVersion"],2)
        self.assertIn("取四万元",str(self.calls[0]))
        self.assertNotIn("核实取现用途",str(self.calls[0]))

    def test_trial_and_resumed_session_finish_together(self):
        self.publish()
        session = self.create()
        history, disclosures = [], []
        turns = [
            ("请问身份证和银行卡带了吗？您要取多少？","证件和卡都带了，我取四万。"),
            ("取现是什么用途？","买二手车。"),
            ("现金交出去难追回，请先暂停取现，去车管所核实。","我知道有风险，先不取现。要去哪里核实"),
            ("建议您到车管所核实过户条件。","我会去车管所核实过户条件。"),
        ]
        for n, (question, answer) in enumerate(turns):
            self.answer.update(dynamic_reply(answer,disclosed=n<2,unresolved=n==2))
            trial = self.admin.post(self.url+"/trial",headers=HEAD,json=dict(
                action="talk",version=2,message=question,history=history,disclosures=disclosures))
            self.assertEqual(trial.status_code,200,trial.json)
            result = trial.json
            session = self.act(session,"send",question)
            self.assertEqual(result["reply"], session["h"][-1])
            self.assertEqual(result["state"],"success" if n==3 else "continue")
            self.assertEqual(result["state"],session["outcome"] or "continue")
            if n==2:
                self.act(session,"pause")
                session = self.staff.get("/sessions/"+session["id"]).json
            history.extend([question,answer])
            disclosures.append(result["disclosed"])
        self.assertEqual(session["status"],"pending")
        self.assertEqual(len(self.calls),8)

    def test_grading_and_rag(self):
        self.publish()
        s = self.act(self.create(),"flow")
        s = self.act(s,"send","请问取现用途？")
        self.answer.clear()
        self.answer.update(EVALUATION)
        s = self.act(s,"grade")
        self.assertEqual(s["score"],10)
        self.assertEqual(s["status"],"done")
        self.assertEqual(s["r"]["coaching"],EVALUATION["coaching"])
        self.assertIn("核实取现用途",str(self.calls[-1]))
        self.assertNotIn("兼职",str(self.calls[-1]))
        self.assertNotIn("内部分析",str(self.calls))
        self.assertEqual(self.staff.get("/sessions").json[0]["sceneId"],self.cid)
        root = Path(app.app.config["TRAINING_DB"]).parent
        (root/"library").mkdir()
        quote = "询问现金去向和收款人关系"
        (root/"library/test.md").write_text("# 新开户客户申请取现\n"+quote+"。",encoding="utf8")
        db = root/"kb.db"
        knowledge.build(root,db)
        self.answer.clear()
        self.answer.update(turn=1,citations=[dict(source_id=1,quote=quote,reason="确认资金用途")])
        with patch.dict(app.app.config,KB_DB=db):
            result = self.act(s,"coach")
        self.assertEqual(result["r"]["coach"]["citations"][0]["quote"],quote)
        self.assertEqual(result["score"],10)
        self.assertEqual(result,self.staff.get("/sessions/"+s["id"]).json)

    def test_memory_after_pause_matches_trial(self):
        self.publish()
        session = self.create()
        q = "身份证和银行卡都带了吗？"
        a = "身份证和银行卡都在包里。"
        self.answer.update(dynamic_reply(a))
        session = self.act(session, "send", q)
        self.act(session, "pause")
        session = self.staff.get("/sessions/"+session["id"]).json
        followup = "您的银行卡是不是在家里？"
        self.answer.update(dynamic_reply("在包里。"))
        updated = self.act(session, "send", followup)
        trial = self.admin.post(self.url+"/trial", headers=HEAD, json=dict(
            action="talk", version=2, message=followup, history=[q,a], disclosures=[False]))
        self.assertEqual(trial.status_code, 200)
        memories = [json.loads(c["messages"][1]["content"])["本场记忆"] for c in self.calls[-2:]]
        self.assertEqual(memories[0], memories[1])
        self.assertIn("包里", str(memories[0]))
        self.assertNotIn("家里", str(memories[0]))
        self.assertNotIn("本场记忆", str(updated))
