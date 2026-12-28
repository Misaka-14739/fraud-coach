import tempfile
import unittest
from unittest.mock import patch

import app


class TrainingTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("auth.identity", return_value={"id": "fixture", "role": "employee", "name": "test"}))
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for change in (patch.dict(app.app.config, TRAINING_DB=temp.name+"/test.sqlite3"),
                       patch.object(app, "client", None)):
            change.start()
            self.addCleanup(change.stop)
        self.web = app.app.test_client()
        self.headers = {"Origin": "http://localhost"}
        self.s = self.web.post("/sessions", headers=self.headers,
                               json=dict(i=0, ai=False, persona="平和")).json
        self.path = "/sessions/" + self.s["id"]

    def act(self, action, text="", expected=200):
        response = self.web.post(self.path, headers=self.headers,
                                 json=dict(action=action, version=self.s["version"], text=text))
        self.assertEqual(response.status_code, expected)
        if expected == 200:
            self.s = response.json

    def test_resume(self):
        self.act("flow")
        self.act("send", "请问用途")
        self.act("pause")
        self.assertEqual(app.app.test_client().get(self.path).json, self.s)
        self.assertTrue(self.s["flow"])
        self.act("send", "资金来源")
        self.assertEqual(len(self.s["h"]), 5)
        self.assertEqual(self.web.get("/sessions").json[0]["rounds"], 2)

    def test_stale(self):
        old = self.s
        self.act("send","请问用途")
        self.s = old
        self.act("send","来源",409)
        self.assertEqual(len(self.web.get(self.path).json["h"]),3)

    def test_delete(self):
        self.act("abandon")
        self.act("send","你好",409)
        self.act("delete")
        self.assertEqual(self.web.get(self.path).status_code,404)

    def test_followup(self):
        for text in ["用途","来源","有风险","先暂停请主管核实，您看好吗"]:
            self.act("send",text)
        self.assertEqual(self.s["provisional"],"success")
        self.act("send","您接下来打算怎么做？")
        self.assertEqual(self.s["status"],"pending")
        self.act("grade")
        self.assertEqual(self.s["r"]["rows"][5]["score"],10)
        self.act("grade",expected=409)

    def test_retry(self):
        self.act("send","请问用途")
        with patch("training.generate",side_effect=ValueError):
            self.act("grade",expected=502)
        self.s = self.web.get(self.path).json
        self.assertEqual(self.s["status"],"pending")
        self.act("grade")
        self.assertEqual(self.s["status"],"done")
        self.assertEqual(self.s["score"],sum(row["score"] for row in self.s["r"]["rows"]))

    def test_bad_origin(self):
        self.assertEqual(self.web.post(self.path, json=dict(action="delete")).status_code,403)

    def test_mode_protection(self):
        with patch.object(app, "client", object()):
            self.act("send","你好",409)

    def test_trace_after_resume(self):
        self.assertNotIn("trace", self.s)
        self.act("send", "你被骗了！")
        self.act("pause")
        self.s = self.web.get(self.path).json
        self.assertNotIn("trace", self.s)
        self.act("send", "抱歉，我理解您赶时间。为了您的资金安全，请问资金来源？")
        self.act("grade")
        points = self.web.get(self.path).json["r"]["trace"]
        self.assertEqual(len(points), 3)
        self.assertLess(points[1]["values"][0], points[0]["values"][0])
        self.assertGreater(points[2]["values"][0], points[1]["values"][0])
        self.assertEqual(points[2]["fact"], 0)

    def test_disclosure(self):
        for message in ["兼职", "来源", "兼职", "有报酬吗", "能看聊天记录吗"]:
            self.act("send", message)
        self.assertNotIn("兼职", self.s["h"][2])
        self.assertNotIn("辛苦费", self.s["h"][6])
        self.assertIn("辛苦费", self.s["h"][8])
        self.act("grade")
        self.assertEqual([p["fact"] for p in self.s["r"]["trace"]], [None,None,0,2,5,4])

    def test_customer_leaves(self):
        for _ in range(2):
            self.act("send", "你被骗了")
        self.assertEqual(self.s["outcome"], "left")
        self.assertNotIn("trace", self.s)
        self.act("grade")
        self.assertEqual(len(self.s["r"]["trace"]), 3)

    def test_repetition(self):
        self.act("send", "请问资金来源？")
        self.act("send", "请问资金来源")
        self.assertIn("刚问过", self.s["h"][-1])
        self.act("grade")
        self.assertEqual(self.s["r"]["trace"][-1]["events"], ["重复提问"])

    def test_legacy(self):
        import training
        with app.app.app_context():
            training.g.user = {"id": "fixture"}
            old = training.load(self.s["id"])
            old.pop("trace")
            self.s = training.save(old)
        self.act("send", "来源")
        self.act("grade")
        self.assertNotIn("trace", self.s["r"])

    def test_normal_and_prefix_scoring(self):
        self.s = self.web.post("/sessions", headers=self.headers,
                               json=dict(i=6, ai=False, persona="急躁")).json
        self.path = "/sessions/" + self.s["id"]
        for line in ["用途", "收款方", "合同", "按常规流程继续办理"]:
            self.act("send", line)
        self.assertEqual(self.s["outcome"], "verified")
        self.act("grade")
        self.assertTrue({1,2,3} <= set(self.s["r"]["rows"][1]["turns"]))

    def test_dynamic_sdk(self):
        import json
        import httpx
        from openai import OpenAI
        from agents import DynamicReply

        def respond(req):
            data = json.loads(json.loads(req.content)["messages"][1]["content"])
            self.assertEqual(data["线索"], app.cases[0][6])
            self.assertEqual(len(data["模拟状态"]), 5)
            reply = DynamicReply(reply="今天刚到账。", disclosed=True, state="continue",
                                 facts=[1], accepted=False, explanation=0, arrangement=0)
            return httpx.Response(200, json=dict(id="test", created=1, model="mock",
                object="chat.completion", choices=[dict(index=0, finish_reason="stop",
                message=dict(role="assistant", content=reply.model_dump_json()))]))

        with OpenAI(api_key="mock", http_client=httpx.Client(
                transport=httpx.MockTransport(respond))) as client, patch("app.client", client):
            self.s = self.web.post("/sessions", headers=self.headers,
                                   json=dict(i=0, ai=True, persona="平和")).json
            self.path = "/sessions/" + self.s["id"]
            self.act("send", "资金来源")
            self.assertEqual(self.s["h"][-1], "今天刚到账。")
            self.assertNotIn("trace", self.s)

    def family_session(self):
        self.s = self.web.post("/sessions", headers=self.headers,
                               json=dict(i=5, ai=False, persona="平和")).json
        self.path = "/sessions/" + self.s["id"]
        for question in ["请问要交什么费？", "收款人是谁？", "是否联系过孩子？"]:
            self.act("send", question)
        self.advice = ("周先生，有时骗子会冒充孩子，或者盗用孩子的聊天账号，以交学费、事情紧急为由要求转账。"
                       "如果只看消息，很难确认对方的真实身份和收款账户。我们先用您平时保存的号码联系孩子，"
                       "或者通过学校官方电话核实。确认之前，您愿意先暂缓这笔转账吗？")
        self.answer = ("明白了，消息也可能是别人冒充孩子发的。我先不转账，用平时存的号码联系孩子，"
                       "联系不上就打学校官方电话核实。")

    def test_explicit_plan_finishes(self):
        self.family_session()
        with patch("training.generate",return_value=dict(reply=self.answer,state="continue",label="")):
            self.act("send",self.advice)
        self.assertEqual(self.s["status"], "pending")
        self.assertEqual(self.s["outcome"], "success")
        self.assertNotIn("provisional",self.s)

    def test_plan_boundary(self):
        from training import confirmed_plan
        self.family_session()
        history = self.s["h"] + [self.advice]
        self.assertFalse(confirmed_plan(6, history + [self.answer]))
        for answer in ["我先给孩子打电话。不过，光凭消息转账具体有什么风险？",
                       "明白了。我先不转账。", self.answer+"但我还是要转。",
                       "如果是冒充的我先不转账，联系学校官方电话核实。"]:
            self.assertFalse(confirmed_plan(5, history+[answer]))

    def test_existing_plan_grade(self):
        import training
        self.family_session()
        with app.app.app_context():
            training.g.user = {"id": "fixture"}
            old = training.load(self.s["id"])
            old["h"].extend([self.advice, self.answer])
            old["trace"].append(old["trace"][-1].copy())
            self.s = training.save(old)
        self.act("grade")
        self.assertEqual(self.s["r"]["outcome"],"成功劝阻")

    def test_coaching_alignment(self):
        import json
        import httpx
        from openai import OpenAI
        from agents import SessionEvaluation, generate

        advice = ["客户还在赶时间，先说明核实需要多久。"]
        def respond(req):
            payload = json.loads(req.content)
            self.assertEqual(payload["response_format"]["json_schema"]["name"], "SessionEvaluation")
            report = SessionEvaluation(hits=[], summary="待核实", issue="", good="", rewrite="", coaching=advice)
            return httpx.Response(200, json=dict(id="test", created=1, model="mock",
                object="chat.completion", choices=[dict(index=0, finish_reason="stop",
                message=dict(role="assistant", content=report.model_dump_json()))]))

        with OpenAI(api_key="mock", http_client=httpx.Client(
                transport=httpx.MockTransport(respond))) as client:
            history = [app.cases[0][5], "您好", "我还赶时间。"]
            def grade():
                return generate(client, "mock", 0, app.cases[0], history, True, False, "manual", "平和", [])
            self.assertEqual(grade()["coaching"], advice)
            history.extend(["请问资金来源？","今天到账的。"])
            self.assertNotIn("coaching", grade())

    def customer_led(self):
        self.family_session()
        self.act("send", "您收到消息后，有没有通过孩子原来的手机号码打电话确认过？或者联系过孩子的班主任，核实学校是否确实有这项收费？")
        answer = "那确实得防着冒充，我先不转了，自己打孩子原来的号码或者联系班主任核实一下。"
        from agents import Reply
        response = Reply(reply=answer, state="continue", facts=[], explanation=0, arrangement=0, accepted=False)
        with patch("agents.simulate", return_value=response):
            self.act("send", "骗子会冒充孩子，以学校缴费为由催促转账。建议您先暂缓这笔转账，我们一起核实清楚，您看可以吗？")
        self.assertEqual(self.s["status"], "active")
        self.assertEqual(self.s["provisional"], "success")

    def test_customer_led_manual(self):
        self.customer_led()
        self.act("grade")
        self.assertEqual(self.s["outcome"], "success")

    def test_customer_led_close(self):
        self.customer_led()
        self.act("pause")
        self.s = self.web.get(self.path).json
        with patch("training.generate", return_value=dict(reply="我会先不转账，联系班主任核实。",state="success",label="成功劝阻")):
            self.act("send","建议您联系班主任核实，也请保留记录。")
        self.assertEqual(self.s["status"],"pending")
        self.assertEqual(self.s["outcome"],"success")

    def test_no_premature_end_on_new_clue_or_pending_request(self):
        from agents import Reply, decide
        from training import confirmed_plan

        answer = ("他还让我先付一笔认证费，说马上退回，我担心这是骗局，先不付了。"
                  "我先挂电话、关网络，麻烦您帮我确认屏幕共享和账户情况，再通过购物平台官方渠道核实退款。")
        reply = Reply(reply=answer, state="success", facts=[1, 2, 3],
                      explanation=3, arrangement=4, accepted=True)
        self.assertEqual(decide(reply, 4, False), "continue")

        clean = Reply(reply="我先不付了，自己通过官方渠道核实退款。", state="success",
                      facts=[1, 2, 3], explanation=3, arrangement=4, accepted=True)
        self.assertEqual(decide(clean, 4, False, new_clue=True), "continue")
        self.assertEqual(decide(clean, 4, False, new_clue=False), "success")

        self.family_session()
        history = self.s["h"] + [self.advice]
        self.assertFalse(confirmed_plan(4, history + [answer]))
        self.assertFalse(confirmed_plan(5, history + [self.answer], [{"fact": 2}]))
        self.assertTrue(confirmed_plan(5, history + [self.answer], [{"fact": None}]))
