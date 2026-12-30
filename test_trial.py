import unittest
from unittest.mock import patch
import json
import app
import test_case_admin as drafts
from test_case_admin import HEAD, API
from test_case_generation import fake_client


def dynamic_reply(text, **changes):
    data=dict(reply=text, state="continue", facts=[], explanation=0,
              arrangement=0, accepted=False, disclosed=False)
    return {**data, **changes}


class TrialTests(unittest.TestCase):
    def setUp(self):
        drafts.DraftTests.setUp(self)
        self.calls=[]
        client=fake_client(dynamic_reply("我想取4万元。",disclosed=True),self.calls)
        self.addCleanup(client.close)
        self.enterContext(patch.object(app,"client",client))
        self.source=dict(title="蔡某",text="后续调阅影像",analysis="内部分析",fiction="取4万元",
                         scenes=[dict(title="取现",brief="接待客户",opening="您好",statement="转入5万元",goals="考核项")])
        self.url=API+"/"+self.admin.post(API,json=self.source,headers=HEAD).json["id"]

    def trial(self,version=2,action="start",**kwargs):
        return self.admin.post(self.url+"/trial",json=dict(version=version,action=action,**kwargs),headers=HEAD)

    def approve(self,version=1):
        self.assertEqual(self.admin.post(self.url+"/approve",json=dict(version=version),headers=HEAD).status_code,200)

    def test_access(self):
        self.approve()
        for client,status in [(self.staff,403),(app.app.test_client(),401)]:
            self.assertEqual(client.post(self.url+"/trial",json={},headers=HEAD).status_code,status)
        self.assertEqual(self.admin.post(self.url+"/trial",json={}).status_code,403)

    def test_version(self):
        self.assertEqual(self.trial(1).status_code,409)
        self.approve()
        self.assertEqual(self.trial(1).status_code,409)
        for v,content,approved in [(2," 取4万元 ",True),(3,"取3万元",False)]:
            self.admin.patch(self.url,json=dict(version=v,fiction=content),headers=HEAD)
            self.assertEqual(self.admin.get(self.url).json["reviewed"],approved)
        self.assertEqual(self.trial(4).status_code,409)
        self.approve(4)
        self.assertEqual(self.trial(5).status_code,200)
        self.admin.post(self.url+"/archive",json=dict(version=5),headers=HEAD)
        self.assertEqual(self.trial(6).status_code,409)

    def test_isolation(self):
        self.approve()
        history=self.admin.get("/sessions").json
        cards=self.staff.get("/case-templates").json
        result=self.trial().json
        self.assertEqual(result["opening"],"您好")
        self.assertNotIn("万元",str(result))
        self.assertEqual(self.trial(action="flow").json["statement"],"转入5万元")
        reply=self.trial(action="talk",message="为什么？",history=["取多少？","4万元"]).json
        self.assertIn("4万元",reply["reply"])
        messages=self.calls[0]["messages"]
        self.assertEqual(json.loads(messages[1]["content"])["本场记忆"][0]["员工原话"],"取多少？")
        self.assertEqual(json.loads(messages[1]["content"])["已审核设定"],"取4万元")
        for hidden in ["内部分析","调阅影像","考核项"]:
            self.assertNotIn(hidden,str(messages))
        self.assertEqual(history,self.admin.get("/sessions").json)
        self.assertEqual(cards,self.staff.get("/case-templates").json)
        self.assertEqual(self.admin.get(self.url).json["version"],2)

    def test_validation(self):
        self.approve()
        for data in [dict(history=["x"]),dict(history=["x"]*40),dict(fiction="override")]:
            self.assertEqual(self.trial(action="talk",message="?",**data).status_code,422)
        self.assertEqual(self.trial(action="talk",message="  ").status_code,422)
        self.assertFalse(self.calls)

    def test_optional_fiction(self):
        self.admin.patch(self.url,json=dict(version=1,fiction=""),headers=HEAD)
        with patch.object(app,"client",None):
            self.assertFalse(self.trial().json["ai"])
            self.assertEqual(self.trial(action="talk",message="好").status_code,503)
        self.admin.patch(self.url,json=dict(version=2,scenes=[dict(title="x")]),headers=HEAD)
        self.assertEqual(self.trial(3).status_code,422)

    def test_personas_and_repair(self):
        self.approve()
        first=self.trial(action="talk",persona="谨慎",message="您和他认识多久？").json
        self.assertIn("为什么",first["reply"])
        self.assertEqual(self.calls,[])
        result=self.trial(action="talk",persona="谨慎",message="为了保障您的资金安全，请问您想取多少？",
                          history=["您和他认识多久？",first["reply"]],disclosures=[False]).json
        self.assertIn("说明核查原因",result["events"])
        self.assertTrue(result["disclosed"])
        self.assertLess(result["values"][2],first["values"][2])
        self.assertEqual(self.trial(action="talk",message="?",persona="未知").status_code,422)

    def test_shared_prompt(self):
        import agents
        self.approve()
        result=self.trial(action="talk",message="请问您今天取多少？",persona="急躁").json
        messages=self.calls[0]["messages"]
        for part in (agents.CLIENT,agents.DYNAMIC):
            self.assertIn(part,messages[0]["content"])
        data=json.loads(messages[1]["content"])
        self.assertEqual(data["性格"],"急躁")
        self.assertEqual(data["模拟状态"],result["values"])
        self.assertNotIn("兼职",str(messages))
        self.assertEqual(self.trial(action="talk",message="?",disclosures=[True]).status_code,422)

    def test_blame_and_leave(self):
        self.approve()
        text="你就是骗子！"
        first=self.trial(action="talk",message=text).json
        self.assertIn("直接指责",first["events"])
        second=self.trial(action="talk",message=text,history=[text,first["reply"]],disclosures=[False]).json
        self.assertEqual(second["state"],"left")
        self.assertEqual(self.calls,[])

    def test_apology_repairs_trust(self):
        self.approve()
        text="你就是骗子！"
        first=self.trial(action="talk",message=text).json
        result=self.trial(action="talk",message="对不起，是我说得不好，为了保障您的资金安全，请问取多少钱？",
                          history=[text,first["reply"]],disclosures=[False]).json
        self.assertIn("道歉修复",result["events"])
        self.assertGreater(result["values"][0],first["values"][0])

    def test_closing(self):
        self.approve()
        for text,new,state in [
            ("我先核实车辆，再决定要不要取现。",False,"continue"),
            ("我先不取了，还需要做什么？",False,"continue"),
            ("我担心被骗，先不取了，去官方渠道核实。",True,"continue"),
            ("我担心被骗，先不取了，去官方渠道核实。",False,"success")]:
            answer=dynamic_reply(text,state="success",facts=[1,2],explanation=3,
                                 arrangement=3,accepted=True,disclosed=new)
            with fake_client(answer,[]) as client, patch.object(app,"client",client):
                r=self.trial(action="talk",message="可能有诈骗风险，建议您先暂停取现，联系官方客服核实，接下来您准备怎么做？",
                             history=["取多少？","4万元","谁转的？","朋友。"],disclosures=[True,True])
                self.assertEqual(r.json["state"],state,r.json)
                self.assertTrue({"提示风险", "说明具体后果"}.intersection(r.json["events"]))
