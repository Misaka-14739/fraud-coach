"""Run with python -m unittest -v. No API key or network required."""
import unittest
from unittest.mock import patch

import httpx
from openai import OpenAI

import app
from agents import Reply, decide, OUTCOMES
from rubric import Evaluation, Hit, score, rules, CAPS


class AppTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("auth.identity", return_value={"id": "fixture", "role": "employee", "name": "test"}))
        self.web = app.app.test_client()
        self.history = [app.cases[0][5], "请问资金来源？"]

    def post(self, history, end=False, origin="http://localhost"):
        return self.web.post("/agent", json=dict(ai=app.client is not None,i=0, h=history, end=end),
                             headers={"Origin": origin})

    @patch("app.client", None)
    def test_offline(self):
        self.assertFalse(self.web.get("/mode").json)
        self.assertIn("reply", self.post(self.history).json)

    def test_origin(self):
        self.assertEqual(self.post(self.history, origin="https://example.org").status_code, 403)

    def test_scores(self):
        def points(codes, flow=False):
            hits = [Hit(code=k, turn=t, note=k) for k, t in codes]
            a = Evaluation(hits=hits, good="", issue="", rewrite="", summary="")
            result = score(0, [""]*9, flow, "manual", OUTCOMES["manual"], a)
            return [r["score"] for r in result["rows"]]
        self.assertEqual(points([("flow",1),("fact0",5),("fact1",1),("fact1",2)])[1],5)
        self.assertEqual(points([], True)[1],5)
        base = [("respect",1),("empathy",1),("blame",2)]
        self.assertEqual(points(base+[("repair",3)])[0],8)
        self.assertEqual(points(base+[("repair",1)])[0],5)

    def test_caps(self):
        for i in range(len(app.cases)):
            for dim,cap in enumerate(CAPS):
                self.assertEqual(sum(weight for _,d,weight,code in rules(i)
                    if d==dim and weight>0 and code!="事后道歉修复信任"),cap)

    def test_early_exit(self):
        r = Reply(reply="再考虑考虑", state="success", facts=[1,2],
                  accepted=True, explanation=3, arrangement=4)
        self.assertEqual(decide(r,4,False),"continue")
        self.assertEqual(decide(r,20,False),"limit")
        r.reply="我先不取，跟您一起核实。"
        self.assertEqual(decide(r,4,False),"success")
        self.assertEqual(decide(r,4,True),"continue")
        r.facts=[1,1,9]
        self.assertEqual(decide(r,4,False),"continue")

    def test_limit(self):
        self.assertEqual(self.post(self.history*21).status_code,400)

    def test_sdk(self):
        def respond(req):
            self.assertIn(b"json_schema", req.content)
            text = Reply(reply="是刚到账的钱。", state="continue", facts=[1],
                         accepted=False, explanation=0, arrangement=0).model_dump_json()
            if b'"Evaluation"' in req.content:
                text = Evaluation(hits=[], good="", issue="", rewrite="", summary="总结").model_dump_json()
            return httpx.Response(200, json=dict(id="test", created=1, model="mock",
                object="chat.completion", choices=[dict(index=0, finish_reason="stop",
                message=dict(role="assistant", content=text))]))

        with OpenAI(api_key="mock", http_client=httpx.Client(
                transport=httpx.MockTransport(respond))) as client, patch("app.client", client):
            self.assertEqual(self.post(self.history, True).status_code, 400)
            reply = self.post(self.history).json["reply"]
            self.assertEqual(reply, "是刚到账的钱。")
            self.assertEqual(len(self.post(self.history+[reply], True).json["rows"]), 6)
