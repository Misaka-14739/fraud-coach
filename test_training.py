import tempfile
import unittest
from unittest.mock import patch

import app


class TrainingTests(unittest.TestCase):
    def setUp(self):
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
