"""Transcribe a single draft. Never persist audio or change the training session."""
import io
import wave
from threading import Lock

from flask import abort, jsonify, request
import openai

from training import load, owner
from voice_text import TRANSCRIPTION_PROMPT, normalize_speech

RATE = 16000
MAX_BYTES = RATE * 2 * 120


def register_voice(app, get_client):
    pending = set()
    lock = Lock()

    @app.post("/sessions/<sid>/voice")
    def transcribe(sid):
        client = get_client()
        if client is None:
            abort(503, "语音输入需要启用 AI 陪练。")
        session = load(sid)
        if (not session["ai"] or session["status"] not in ("active", "paused")
                or session["outcome"] or request.args.get("version", type=int) != session["version"]):
            abort(409, "训练进度已变化，请刷新后继续。")
        if request.mimetype != "audio/pcm":
            abort(415, "录音格式不支持。")
        size = request.content_length
        if size is None or size > MAX_BYTES:
            abort(413, "录音最长 120 秒。")
        if size < RATE or size % 2:
            abort(400, "请至少说半秒再转写。")
        # Only this route accepts larger requests. Raw mono PCM avoids multipart temp files.
        request.max_content_length = MAX_BYTES
        uid = owner()
        with lock:
            if uid in pending:
                abort(429, "上一段录音还在转写，请稍后再试。")
            pending.add(uid)
        try:
            pcm = request.get_data(cache=False)
            if not pcm.strip(b"\0"):
                abort(422, "没有检测到声音，请检查麦克风。")
            buf = io.BytesIO()
            with wave.open(buf, "wb") as audio:
                audio.setparams((1, 2, RATE, 0, "NONE", ""))
                audio.writeframes(pcm)
            try:
                result = client.audio.transcriptions.create(
                    model="gpt-4o-mini-transcribe", language="zh",
                    prompt=TRANSCRIPTION_PROMPT,
                    file=("speech.wav", buf.getvalue(), "audio/wav"),
                )
            except openai.OpenAIError:
                abort(502, "语音转写失败，请检查网络、模型权限和额度，或改用文字。")
            text = (getattr(result, "text", None) or "").strip()
            if not text:
                abort(422, "没听清，请重新录音或输入文字。")
            return jsonify(text=normalize_speech(text))
        finally:
            with lock:
                pending.discard(uid)
