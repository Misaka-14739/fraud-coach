import io
import tempfile
import unittest
import wave
from unittest.mock import Mock, patch

import openai

import app
from voice import MAX_BYTES


class VoiceTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(app.app.config, TRAINING_DB=temp + "/voice.sqlite3"))
        self.identity = self.enterContext(patch("auth.identity", return_value=dict(id="a", role="employee", name="emp")))
        self.client = self.enterContext(patch.object(app, "client", Mock()))
        self.create = self.client.audio.transcriptions.create
        self.create.return_value.text = " 请问您要取多少钱？ "
        self.web = app.app.test_client()
        self.headers = {"Origin": "http://localhost"}
        self.session = self.web.post("/sessions", headers=self.headers,
                                     json=dict(i=0, persona="平和", ai=True)).json
        self.path = "/sessions/" + self.session["id"]
        self.url = self.path + "/voice?version=" + str(self.session["version"])

    def post(self, data=b"\x01\x02" * 16000):
        return self.web.post(self.url, headers=self.headers, data=data, content_type="audio/pcm")

    def test_wav_and_unchanged_session(self):
        data = b"\x20\x13" * 160000
        response = self.post(data)
        self.assertEqual(response.json, {"text": "请问您要取多少钱？"})
        self.assertIn("no-store", response.headers["Cache-Control"])
        args = self.create.call_args.kwargs
        self.assertEqual(args["language"], "zh")
        with wave.open(io.BytesIO(args["file"][1])) as audio:
            self.assertEqual((audio.getnchannels(), audio.getframerate(), audio.getsampwidth()), (1,16000,2))
            self.assertEqual(audio.readframes(160000), data)
        self.assertEqual(self.web.get(self.path).json, self.session)
        self.assertEqual(self.web.post(self.path, headers=self.headers, data=data,
                                       content_type="application/json").status_code, 413)

    def test_access(self):
        self.assertEqual(self.web.post(self.url).status_code, 403)
        self.identity.return_value = dict(id="b", role="employee")
        self.assertEqual(self.post().status_code, 404)
        self.identity.return_value = None
        self.assertEqual(self.post().status_code, 401)
        self.create.assert_not_called()

    def test_bad_audio(self):
        self.assertEqual(self.web.post(self.url, headers=self.headers, json={}).status_code, 415)
        for data, status in [(b"x", 400), (bytes(32000), 422), (bytes(MAX_BYTES+2), 413)]:
            self.assertEqual(self.post(data).status_code, status)
        self.create.assert_not_called()

    def test_mode_and_stale(self):
        with patch.object(app, "client", None):
            self.assertEqual(self.post().status_code, 503)
        self.web.post(self.path, headers=self.headers, json=dict(action="pause", version=self.session["version"]))
        self.assertEqual(self.post().status_code, 409)
        self.create.assert_not_called()

    def test_retry(self):
        self.create.side_effect = openai.OpenAIError("private")
        response = self.post()
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("private", response.json["error"])
        self.create.side_effect = None
        self.create.return_value.text = " "
        self.assertEqual(self.post().status_code, 422)
        self.create.return_value.text = "您好"
        self.assertEqual(self.post().json, dict(text="您好"))

    def test_speech_draft_only(self):
        self.create.return_value.text = "你好, 請問今天你準備取多少錢?"
        self.assertEqual(self.post().json, {"text": "你好，请问今天你准备取多少钱？"})
        self.create.assert_called_once()
        prompt = self.create.call_args.kwargs["prompt"]
        self.assertIn("账户流水", prompt)
        self.assertIn("转账", prompt)
        self.assertEqual(self.web.get(self.path).json, self.session)

    def test_preserve_facts(self):
        from voice_text import normalize_speech
        for raw, expected in [
            ("不是五萬元, 是六萬元!", "不是五万元，是六万元！"),
            ("06:59轉帳50,000.25元; 未到帳。", "06:59转账50,000.25元；未到账。"),
            ("請查帳戶流水, 不要匯款。", "请查账户流水，不要汇款。"),
            ("請核對: A01@example.com", "请核对： A01@example.com"),
            ("取3万元，转入5万元。", "取3万元，转入5万元。"),
        ]:
            with self.subTest(raw=raw):
                self.assertEqual(normalize_speech(raw), expected)
