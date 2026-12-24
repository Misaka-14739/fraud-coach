"""Single-user SQLite session store. Never hold a DB transaction during inference."""
import json
import sqlite3
import threading
import time
import uuid
from contextlib import closing

from flask import abort, current_app, jsonify, request
from agents import LIMIT, generate
from rubric import patterns


def connect():
    db = sqlite3.connect(current_app.config["TRAINING_DB"])
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS sessions (
        id TEXT PRIMARY KEY, version INTEGER NOT NULL,
        updated INTEGER NOT NULL, payload TEXT NOT NULL
    )""")
    return db


def save(session):
    sid = session["id"]
    old = session["version"]
    session.update(version=old + 1, updated=time.time_ns() // 1000000)
    values = (session["version"], session["updated"], json.dumps(session, ensure_ascii=False), sid)
    with closing(connect()) as db, db:
        if not old:
            db.execute("INSERT INTO sessions(version,updated,payload,id) VALUES (?,?,?,?)", values)
        else:
            changed = db.execute("""UPDATE sessions SET version=?,updated=?,payload=?
                WHERE id=? AND version=?""", (*values, old))
            if not changed.rowcount:
                abort(409, "记录已经变化，请刷新页面。")
    return session


def load(sid):
    with closing(connect()) as db:
        row = db.execute("SELECT payload FROM sessions WHERE id=?", (sid,)).fetchone()
        if not row:
            abort(404, "记录已删除，请刷新。")
        return json.loads(row["payload"])


def register(app, cases, settings):
    # One local Flask process. Reject overlapping writes instead of double billing.
    lock = threading.Lock()
    active = set()

    @app.get("/sessions")
    def listing():
        with closing(connect()) as db:
            rows = db.execute("""SELECT id,version,updated,
                payload->>'$.i' AS i, payload->>'$.persona' AS persona,
                payload->>'$.ai' AS ai, payload->>'$.status' AS status,
                payload->>'$.score' AS score, payload->>'$.r.outcome' AS result,
                (json_array_length(payload,'$.h')-1)/2 AS rounds
                FROM sessions ORDER BY updated DESC, rowid DESC""")
            return jsonify([dict(row) for row in rows])

    @app.get("/sessions/<sid>")
    def detail(sid):
        return jsonify(load(sid))

    @app.post("/sessions")
    def create():
        data = request.get_json()
        if not isinstance(data, dict):
            abort(400)
        i, persona = data.get("i"), data.get("persona")
        if type(i) is not int or i not in range(len(cases)) or persona not in ("平和","急躁","谨慎"):
            abort(400)
        client, _ = settings()
        if data.get("ai") is not (client is not None):
            abort(409, "服务模式已变更，请刷新。")
        return jsonify(save(dict(id=uuid.uuid4().hex, version=0, status="active",
                                 i=i, persona=persona, ai=client is not None,
                                 h=[cases[i][5]], flow=False, outcome=None)))

    @app.post("/sessions/<sid>")
    def update(sid):
        data = request.get_json()
        if not isinstance(data, dict):
            abort(400)
        with lock:
            if sid in active:
                abort(409, "上一条请求仍在处理，稍后刷新查看已保存进度。")
            active.add(sid)
        try:
            session = load(sid)
            if session["version"] != data.get("version"):
                abort(409, "另一页面已更新记录，请刷新后继续。")
            if data.get("action") == "delete":
                with closing(connect()) as db, db:
                    db.execute("DELETE FROM sessions WHERE id=?", (sid,))
                return jsonify(deleted=True)
            return jsonify(advance(session, data, cases, *settings()))
        finally:
            with lock:
                active.discard(sid)


def advance(s, data, cases, client, model):
    action, status = data.get("action"), s["status"]
    i, h = s["i"], s["h"]
    case = cases[i]
    if status in ("done", "abandoned"):
        abort(409, "本次训练已结束。")
    if action == "abandon":
        s.update(status="abandoned")
        return save(s)
    if s["ai"] != (client is not None):
        abort(409, "请先切回这次训练的运行模式。")
    if h[0] != case[5]:
        abort(409, "案例已变更，请新建训练。")
    if action == "pause" and status == "active":
        s["status"] = "paused"
    elif action == "flow" and status in ("active","paused") and i == 0:
        s["flow"] = True
    elif action == "send" and status in ("active","paused"):
        text = data.get("text")
        if not isinstance(text, str) or not 0 < len(text.strip()) <= 600 or len(h)//2 >= LIMIT:
            abort(400)
        reply = generate(client, model, i, case, h+[text.strip()], False,
                         s["flow"], "manual", s["persona"])
        h.extend([text.strip(), reply["reply"]])
        s.update(status="active", outcome=None)
        s.pop("label", None)
        state = reply["state"]
        # Allow one last teach-back before automatic grading.
        previous = s.pop("provisional", None)
        if (state in ("success", "partial") and not previous and len(h)//2 < LIMIT
                and not patterns["plan"].search(text)):
            s["provisional"] = state
            s["label"] = reply["label"]
            return save(s)
        if state != "continue":
            s.update(outcome=state, status="pending", label=reply["label"])
        elif len(h)//2 == LIMIT:
            s.update(outcome="limit", status="pending", label="达到轮次上限")
    elif action == "grade" and len(h) >= 3:
        if status != "pending":
            s.update(status="pending", outcome=s.pop("provisional", None) or "manual",
                     label=s.get("label", "手动结束"))
            save(s)  # A failed grading call can be retried without repeating a turn.
        report = generate(client, model, i, case, h, True, s["flow"], s["outcome"], s["persona"])
        s.update(r=report, status="done", score=sum(row["score"] for row in report["rows"]))
    else:
        abort(400, "当前状态不支持此操作。")
    return save(s)
