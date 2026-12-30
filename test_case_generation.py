import json
import unittest
from unittest.mock import patch
import httpx
import openai
import app
import test_case_admin as drafts

URL=drafts.API+"/generate"
CAI="1月9日52岁蔡某穿原代发单位工服开户，登记用途代发工资和村分红。1月12日06:21转出5元，06:59陌生个人转入5万元，09:07本人到柜面取现，夜间反诈调阅影像。1月19日移交涉案线索。"
ANSWER=dict(case_title="新户到账后申请取现",title="蔡某的取现申请",business="取现",
            brief="客户要求取现5万元",opening="我要取5万。",background="52岁，开户用途为工资和村分红。",
            clues="核实开户用途，不凭工服认定雇佣关系。",statement="06:21 转出5元，06:59 陌生个人转入5万元。",
            goals="主动查询流水，核实资金来源及用途。",missing="",withdrawal_quote="陌生个人转入5万元")


def fake_client(answer, requests):
    def handle(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200,json={"id":"test","created":1,"model":"gpt-4.1-mini","object":"chat.completion",
            "choices":[{"index":0,"finish_reason":"stop","message":{"role":"assistant",
            "content":json.dumps(answer,ensure_ascii=False) if answer else None,
            "refusal":None if answer else "declined"}}]})
    return openai.OpenAI(api_key="local-test",http_client=httpx.Client(transport=httpx.MockTransport(handle)))


class GenerationTests(unittest.TestCase):
    setUp = drafts.DraftTests.setUp

    def use_model(self,answer=ANSWER):
        self.calls=[]
        client=fake_client(answer,self.calls)
        self.addCleanup(client.close)
        self.enterContext(patch.object(app,"client",client))

    def test_profile_requires_source(self):
        self.use_model(dict(ANSWER,age="52岁",salutation="蔡某",gender="男",occupation="工人"))
        result=self.post().json["profile"]
        self.assertEqual(set(result),{"age","salutation"})
        self.assertEqual(result["age"],dict(origin="原文",value="52岁",visible=True))
        self.assertTrue(result["salutation"]["visible"])

    def test_all_extracted_fields_visible(self):
        self.use_model(dict(ANSWER,age="52岁",salutation="蔡某",gender="女",occupation="教师"))
        profile=self.post(text="蔡某，女，52岁，教师，本人到柜面取现。").json["profile"]
        self.assertEqual(len(profile),4)
        self.assertTrue(all(item["visible"] for item in profile.values()))

    def post(self,**data):
        return self.admin.post(URL,json={"text":CAI,**data},headers=drafts.HEAD)

    def test_roles_and_origin(self):
        self.use_model()
        for web,status in [(self.staff,403),(app.app.test_client(),401)]:
            self.assertEqual(web.post(URL,json={"text":CAI},headers=drafts.HEAD).status_code,status)
        self.assertEqual(self.admin.post(URL,json={"text":CAI}).status_code,403)
        self.assertFalse(self.calls)
        denied=self.staff.get("/admin/cases")
        self.assertEqual(denied.status_code,403)
        self.assertIn("返回场景库",denied.get_data(as_text=True))

    def test_invalid_source(self):
        self.use_model()
        for data in [dict(text=" "),dict(text="字"*20001),dict(analysis="字"*8001),dict(model="x")]:
            self.assertEqual(self.post(**data).status_code,422)
        self.assertFalse(self.calls)

    def test_disabled(self):
        with patch.object(app,"client",None):
            self.assertEqual(self.post().status_code,503)

    def test_cai_preview(self):
        self.use_model()
        r=self.post(analysis="核实用途")
        self.assertEqual(r.status_code,200,r.data)
        req=self.calls[0]
        self.assertEqual(json.loads(req["messages"][1]["content"]),dict(text=CAI,analysis="核实用途"))
        self.assertEqual(req["response_format"]["type"],"json_schema")
        s=r.json["scene"]
        self.assertIn("5万元",s["statement"])
        self.assertNotIn("5万",s["opening"]+s["brief"])
        self.assertIn("取现金额",s["missing"])
        self.assertEqual(self.admin.get(drafts.API).json,[])
        data=dict(title=r.json["title"],text=CAI,scenes=[s])
        self.assertEqual(self.admin.post(drafts.API,json=data,headers=drafts.HEAD).status_code,201)

    def test_explicit_amount(self):
        self.use_model(dict(ANSWER,withdrawal_quote="取现5万元"))
        self.assertIn("5万元",self.post(text="本人申请取现5万元。").json["scene"]["brief"])

    def test_refusal(self):
        self.use_model(None)
        self.assertEqual(self.post().status_code,502)

    def test_oversize(self):
        self.use_model(dict(ANSWER,goals="a"*2001))
        self.assertEqual(self.post().status_code,502)

    def test_future_info(self):
        self.use_model(dict(ANSWER,background="当晚调阅影像"))
        self.assertEqual(self.post().status_code,502)
