import random
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import app
import case_engine as engine


class CaseTests(unittest.TestCase):
    def test_batch(self):
        rng = random.Random(714)
        for key, spec in engine.TEMPLATES.items():
            for level in engine.LEVELS:
                names, jobs, facts, amounts = set(), set(), set(), set()
                for _ in range(100):
                    case = engine.generate_case(app.cases, key, level, rng)
                    name, age, job = case[3].split(" · ")
                    names.add(name)
                    jobs.add(job)
                    facts.add(tuple(case[6:10]))
                    self.assertTrue(spec["age"][0] <= int(age.split()[0]) <= spec["age"][1])
                    self.assertIn(job, spec["jobs"])
                    self.assertEqual(case[2], level)
                    self.assertEqual("核查提示" in case[4], level == "初级")
                    self.assertNotIn("{", "".join(case[:12]))
                    values = re.findall(r"[0-9][0-9,]+(?= 元)", "".join(case[4:10]+case[16:]))
                    self.assertEqual(len(set(values)), 1)
                    amount = int(values[0].replace(",", ""))
                    amounts.add(amount)
                    self.assertTrue(spec["amount"][0]*100 <= amount <= spec["amount"][1]*100)
                    if spec["base"] == 0:
                        for idx in [4,5,16]:
                            self.assertIn(values[0], case[idx])
                for pool in (names,jobs,facts,amounts):
                    self.assertGreater(len(pool), 1)

    def setUp(self):
        self.enterContext(patch("auth.identity", return_value={"id": "fixture", "role": "employee", "name": "test"}))
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for change in [patch.object(app, "client", None),
                       patch.dict(app.app.config, TRAINING_DB=Path(temp.name)/"test.db")]:
            change.start()
            self.addCleanup(change.stop)
        self.web = app.app.test_client()
        self.opts = dict(i=0, persona="平和", ai=False, level="高级", template="cash")

    def post(self, data, path="/sessions"):
        return self.web.post(path, json=data, headers={"Origin":"http://localhost"})

    def test_snapshot(self):
        s = self.post(self.opts).json
        path = "/sessions/"+s["id"]
        for key in ("snapshot","trace","statement","takeaway"):
            self.assertNotIn(key, s)
        self.assertEqual(s["h"], [s["brief"][5]])
        with patch.dict(engine.TEMPLATES, {}, clear=True):
            for op in ["flow","pause","send","grade"]:
                s = self.post(dict(version=s["version"],action=op,text="请问用途？"),path).json
                self.assertEqual(self.web.get(path).json, s)
                self.assertIn(re.search(r"[\d,]+ 元", s["brief"][4])[0], s["statement"])
        self.assertEqual(s["status"], "done")
        self.assertTrue(s["takeaway"])
        self.assertEqual(self.web.get("/sessions").json[0]["customer"], s["brief"][3])

    def test_invalid(self):
        for override in (dict(i=1),dict(level="未知"),dict(template=[]),dict(template="other")):
            self.assertEqual(self.post(self.opts | override).status_code,400)

    def test_custom(self):
        spec = dict(engine.TEMPLATES["cash"], title="另一笔取现")
        with patch.dict(engine.TEMPLATES, other=spec):
            self.assertEqual(self.web.get("/case-templates").json[-1]["key"], "other")
            self.assertEqual(self.post(self.opts | dict(template="other")).json["brief"][0],spec["title"])

    def test_model_receives_snapshot(self):
        import json
        from unittest.mock import Mock
        from agents import DynamicReply
        sdk = Mock()
        parse = sdk.chat.completions.parse
        parse.return_value.choices = [Mock(message=Mock(parsed=DynamicReply(
            reply="今天上午刚到账，说是帮忙结算的。", disclosed=True, state="continue",
            facts=[1], accepted=False, explanation=0, arrangement=0)))]
        with patch.object(app, "client", sdk):
            s = self.post(self.opts | dict(ai=True)).json
            next_turn = self.post(dict(version=s["version"], action="send", text="请问资金来源？"),
                                  "/sessions/"+s["id"]).json
        payload = json.loads(parse.call_args.kwargs["messages"][1]["content"])
        self.assertEqual(payload["人物"], s["brief"][3])
        self.assertEqual(payload["背景"], s["brief"][4])
        self.assertIn(payload["线索"], engine.TEMPLATES["cash"]["facts"]["0"])
        self.assertEqual(next_turn["brief"], s["brief"])

    def test_all_levels_resume_and_review(self):
        for key, spec in engine.TEMPLATES.items():
            for level in engine.LEVELS:
                with self.subTest(template=key, level=level):
                    opts = self.opts | dict(i=spec["base"], template=key, level=level)
                    first = s = self.post(opts).json
                    path = "/sessions/" + first["id"]
                    for op in ("send", "pause", "send", "grade"):
                        s = self.post(dict(version=s["version"], action=op,
                                           text="您好，请问这笔业务的用途？"), path).json
                        s = self.web.get(path).json
                        self.assertEqual(s["brief"], first["brief"])
                        self.assertEqual(s["h"][0], first["h"][0])
                        self.assertEqual(s["level"], level)
                    self.assertEqual(s["status"], "done")
                    self.assertEqual(len(s["h"]), 5)
                    self.assertNotEqual(self.post(opts).json["id"], first["id"])
                    self.assertEqual(self.web.get(path).json, s)
