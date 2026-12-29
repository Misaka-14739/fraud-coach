"""Local multi-user development server."""
import json
import os
from pathlib import Path

import openai
from dotenv import load_dotenv
from flask import Flask, abort, jsonify, request

import knowledge
import auth
import case_admin
from training import register
from voice import register_voice
from werkzeug.exceptions import HTTPException
import sqlite3
from agents import generate, OUTCOMES, LIMIT

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 128 * 1024
cases = json.loads((ROOT / "static/cases.json").read_text(encoding="utf8"))
model = os.getenv("OPENAI_MODEL") or "gpt-4.1-mini"
client = None
if os.getenv("ENABLE_AI", "").lower() == "true":
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("请先在 .env 中填写 OPENAI_API_KEY，或关闭 ENABLE_AI")
    client = openai.OpenAI(timeout=45, max_retries=0, base_url="https://api.openai.com/v1")


app.config["TRAINING_DB"] = ROOT / "training.sqlite3"
register(app, cases, lambda: (client, model))
register_voice(app, lambda: client)


@app.after_request
def no_cache(response):
    response.headers["Cache-Control"] = "no-store"
    return response


@app.errorhandler(HTTPException)
def http_error(error):
    return jsonify(error=error.description), error.code


@app.errorhandler(sqlite3.Error)
def database_error(error):
    return jsonify(error="读写训练数据库失败，请检查目录写入权限与可用空间。"), 503


@app.errorhandler(ValueError)
@app.errorhandler(openai.OpenAIError)
def inference_error(error):
    message = "模型调用或评分校验失败，请检查模型权限并重试。"
    if isinstance(error, openai.AuthenticationError):
        message = "密钥验证失败，请检查 .env 并重启。"
    elif isinstance(error, openai.RateLimitError):
        message = "请检查 API 额度或稍后再试。"
    elif isinstance(error, openai.APIConnectionError):
        message = "无法连接 OpenAI，请检查网络。"
    return jsonify(error=message), 502


@app.before_request
def local_only():
    if request.host.split(":")[0] not in ("127.0.0.1", "localhost"):
        abort(403)
    if request.method in ("POST", "PATCH", "PUT", "DELETE") and request.origin != request.host_url.rstrip("/"):
        abort(403)


auth.install(app)
app.extensions["case_ai"] = lambda: (client, model)
app.register_blueprint(case_admin.bp)


@app.get("/api/published-scenes")
def published_scenes():
    response = case_admin.published_catalog()
    response.headers["Cache-Control"] = "private, no-store"
    return response


@app.get("/")
def index():
    return app.send_static_file("index.html")


@app.get("/knowledge")
def knowledge_page():
    return app.send_static_file("knowledge.html")


@app.get("/knowledge/status")
def knowledge_status():
    try:
        total, vectors = knowledge.index_status(app.config.get("KB_DB", knowledge.DB))
    except sqlite3.Error:
        abort(503, "知识索引无法读取")
    return jsonify(total=total, vectors=vectors, enabled=client is not None)


@app.post("/knowledge/search")
def knowledge_search():
    data = request.get_json()
    if not isinstance(data, dict) or not isinstance(data.get("query"), str):
        abort(400, "请输入检索内容")
    hybrid = data.get("hybrid", False)
    if not isinstance(hybrid, bool):
        abort(400, "检索模式无效")
    if hybrid and client is None:
        abort(503, "请检查 ENABLE_AI 和密钥，或使用本地检索")
    try:
        hits = knowledge.search(data["query"], app.config.get("KB_DB", knowledge.DB),
                                client=client if hybrid else None)
        return jsonify(hits)
    except openai.OpenAIError:
        abort(502, "向量请求失败，请检查网络、密钥或额度。可改用本地检索。")
    except ValueError as err:
        abort(400, str(err))
    except sqlite3.Error:
        abort(503, "知识索引无法读取，请重新运行 python knowledge.py build")


@app.get("/mode")
def mode():
    return jsonify(client is not None)


@app.post("/agent")
def agent():
    data = request.get_json()
    if not isinstance(data, dict):
        abort(400)
    i, history, end = (data.get(k) for k in ("i", "h", "end"))
    if (type(i) is not int or not 0 <= i < len(cases)
            or type(end) is not bool or not isinstance(history, list)
            or len(history) < 2 or len(history) % 2 != int(end)
            or history[0] != cases[i][5]
            or not all(isinstance(s, str) and 0 < len(s.strip()) <= 3000 for s in history)):
        abort(400)
    if data.get("ai") is not (client is not None):
        return jsonify(error="运行模式已变更，请刷新页面"), 409
    outcome = data.get("outcome", "manual")
    persona = data.get("persona", "平和")
    if (len(history)//2 > LIMIT or not isinstance(outcome, str) or outcome not in OUTCOMES
            or persona not in ("平和", "急躁", "谨慎")):
        abort(400)
    return jsonify(generate(client, model, i, cases[i], history, end,
                            i == 0 and data.get("flow") is True, outcome, persona))


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=8000, debug=False)
