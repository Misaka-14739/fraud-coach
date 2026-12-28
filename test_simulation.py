import json
import unittest
from pathlib import Path
from unittest.mock import patch

import app
import test_case_admin as drafts
from test_case_admin import API, HEAD
from test_case_generation import fake_client, CAI

URL=API+'/simulate'
GAP='实际取现金额未提供'
SOURCE=dict(text=CAI,scene=dict(title="蔡某取现",missing=GAP))
SUGGESTION=dict(gap=GAP, setting="问到金额时表示想取两万元。")


class SimulationTests(unittest.TestCase):
    setUp=drafts.DraftTests.setUp
    create=drafts.DraftTests.create

    def model(self,items):
        calls=[]
        client=fake_client(dict(items=items),calls)
        self.addCleanup(client.close)
        self.enterContext(patch.object(app,'client',client))
        return calls

    def test_unauthorized(self):
        calls=self.model([])
        self.assertEqual(self.staff.post(URL,json=SOURCE,headers=HEAD).status_code,403)
        self.assertEqual(self.admin.post(URL,json=SOURCE).status_code,403)
        self.assertEqual(app.app.test_client().post(URL,json=SOURCE,headers=HEAD).status_code,401)
        self.assertEqual(calls,[])

    def test_cai(self):
        calls=self.model([SUGGESTION,SUGGESTION,dict(gap="其他缺口",setting="虚构")])
        result=self.admin.post(URL,json=SOURCE,headers=HEAD)
        self.assertEqual(result.json,dict(items=[SUGGESTION]))
        self.assertEqual(self.admin.get(API).json,[])
        self.assertNotIn("id",json.loads(calls[0]['messages'][1]['content'])['scene'])

    def test_gong(self):
        case=json.loads(Path(__file__).with_name("gong_case.json").read_text(encoding="utf8"))
        item=dict(gap="取现用途",setting="询问用途时说家中装修。")
        self.model([item,SUGGESTION])
        data=dict(text=case['text'],scene=case['scenes'][0])
        self.assertEqual(self.admin.post(URL,json=data,headers=HEAD).json,dict(items=[item]))
        data.update(fiction=item['setting'])
        self.assertEqual(self.admin.post(URL,json=data,headers=HEAD).json,dict(items=[]))

    def test_incomplete(self):
        with patch.object(app,"client",None):
            self.assertEqual(self.admin.post(URL,json=SOURCE,headers=HEAD).status_code,503)
            self.assertEqual(self.admin.post(URL,json=dict(text=CAI,scene={"title":"x"}),headers=HEAD).status_code,422)

    def test_review(self):
        url=self.create()
        def approve(web,version):
            return web.post(url+'/approve',json=dict(version=version),headers=HEAD)
        self.assertEqual(approve(self.admin,1).status_code,409)
        self.assertEqual(self.admin.patch(url,json=dict(version=1,reviewed=True),headers=HEAD).status_code,422)
        original=self.admin.get(url).json
        saved=self.admin.patch(url,json=dict(version=1,fiction="虚构"),headers=HEAD).json
        self.assertFalse(saved['reviewed'])
        self.assertEqual(approve(self.staff,2).status_code,403)
        self.assertEqual(approve(self.admin,1).status_code,409)
        approved=approve(self.admin,2).json
        self.assertTrue(approved['reviewed'])
        for key in ['text','analysis','scenes']:
            self.assertEqual(original[key],approved[key])
        self.assertFalse(self.admin.patch(url,json=dict(version=3,text="变化"),headers=HEAD).json['reviewed'])
        self.assertTrue(approve(self.admin,4).json['reviewed'])
        self.assertFalse(self.admin.patch(url,json=dict(version=5,fiction="内容更新"),headers=HEAD).json['reviewed'])

    def test_archived(self):
        url=self.create()
        self.admin.patch(url,json=dict(version=1,fiction="手工设定"),headers=HEAD)
        self.admin.post(url+"/archive",json=dict(version=2),headers=HEAD)
        self.assertEqual(self.admin.post(url+"/approve",json=dict(version=3),headers=HEAD).status_code,409)
        self.assertEqual(self.admin.post(url+"/restore",json=dict(version=3),headers=HEAD).json["fiction"],"手工设定")


