"""User-scoped SQLite session store. Never hold a DB transaction during inference."""
import json
import re
import sqlite3
import threading
import time
import uuid

import assignments
import case_admin
import knowledge
from rag_review import coach
from contextlib import closing

from flask import abort, g, current_app, jsonify, request
from agents import LIMIT, NORMAL, OUTCOMES, open_concern, generate
from rubric import patterns
from behavior import initial
from case_engine import generate_case, LEVELS, TEMPLATES


def owner():
    return g.user["id"]


def connect():
    db = sqlite3.connect(current_app.config["TRAINING_DB"])
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS sessions (
        id TEXT PRIMARY KEY, version INTEGER NOT NULL,
        updated INTEGER NOT NULL, payload TEXT NOT NULL, owner_id TEXT
    )""")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if "owner_id" not in {r[1] for r in db.execute("PRAGMA table_info(sessions)")}:
            db.execute("ALTER TABLE sessions ADD COLUMN owner_id TEXT")
        db.execute("CREATE INDEX IF NOT EXISTS by_owner ON sessions(owner_id, updated)")
    db.executescript(assignments.SCHEMA)
    return db


def save(session):
    sid = session["id"]
    old = session["version"]
    session.update(version=old + 1, updated=time.time_ns() // 1000000)
    values = (session["version"], session["updated"], json.dumps(session, ensure_ascii=False), sid)
    with closing(connect()) as db, db:
        if not old:
            if session.get("sceneId"):
                db.execute("BEGIN IMMEDIATE")
                if case_admin.publication(db, session["sceneId"])["live"] != session["sceneVersion"]:
                    abort(409, "场景已更新或下架，请刷新。")
            db.execute("INSERT INTO sessions(version,updated,payload,id,owner_id) VALUES (?,?,?,?,?)", (*values, owner()))
        else:
            changed = db.execute("""UPDATE sessions SET version=?,updated=?,payload=?
                WHERE id=? AND version=? AND owner_id=?""", (*values, old, owner()))
            if not changed.rowcount:
                abort(409, "记录已经变化，请刷新页面。")
        assignments.record(db, session, not old)
    return session


def load(sid):
    with closing(connect()) as db:
        row = db.execute("SELECT payload FROM sessions WHERE id=? AND owner_id=?", (sid, owner())).fetchone()
        if not row:
            abort(404, "记录已删除，请刷新。")
        return json.loads(row["payload"])


def public(session):
    # Keep simulation inputs out of live API responses.
    result = {k: v for k, v in session.items() if k not in ("trace", "snapshot", "role", "goals")}
    if "snapshot" in session:
        case = session["snapshot"]
        result["brief"] = case[:6]
        if session.get("sceneId"):
            result["hasFlow"] = bool(session["role"]["流水"])
            if session["flow"]:
                result["statement"] = session["role"]["流水"]
            if session["status"] == "done":
                result["takeaway"] = session["goals"]
            return result
        if session["flow"]:
            result["statement"] = case[16]
        if session["status"] == "done":
            result["takeaway"] = case[10]
    return result


def register(app, cases, settings):
    # One local Flask process. Reject overlapping writes instead of double billing.
    assignments.register(app, cases, settings, connect)
    lock = threading.Lock()
    active = set()

    @app.get("/case-templates")
    def catalog():
        return jsonify([dict(key=k, title=v["title"], base=v["base"])
                        for k, v in TEMPLATES.items()])

    @app.get("/sessions")
    def listing():
        with closing(connect()) as db:
            rows = db.execute("""SELECT id,version,updated,
                payload->>'$.taskTitle' AS taskTitle, payload->>'$.i' AS i, payload->>'$.sceneId' AS sceneId, payload->>'$.snapshot[0]' AS title,
                payload->>'$.snapshot[2]' AS level, payload->>'$.snapshot[3]' AS customer, payload->>'$.persona' AS persona,
                payload->>'$.ai' AS ai, payload->>'$.status' AS status,
                payload->>'$.score' AS score, payload->>'$.r.outcome' AS result,
                (json_array_length(payload,'$.h')-1)/2 AS rounds
                FROM sessions WHERE owner_id=? ORDER BY updated DESC, rowid DESC""", (owner(),))
            return jsonify([dict(row) for row in rows])

    @app.get("/sessions/<sid>")
    def detail(sid):
        return jsonify(public(load(sid)))

    @app.post("/sessions")
    def create():
        data = request.get_json()
        if not isinstance(data, dict):
            abort(400)
        task = {}
        if "taskId" in data:
            if set(data) != {"taskId"}:
                abort(400)
            tid = data["taskId"]
            with closing(connect()) as db:
                data, title, threshold = assignments.session_config(db, tid)
            task = dict(taskId=tid, taskTitle=title, taskThreshold=threshold)
        i, persona = data.get("i"), data.get("persona")
        if persona not in ("平和","急躁","谨慎"):
            abort(400)
        client, _ = settings()
        if data.get("ai") is not (client is not None):
            abort(409, "服务模式已变更，请刷新。")
        extra = {}
        if "sceneId" in data:
            cid, version, level = data["sceneId"], data.get("sceneVersion"), data.get("level")
            if (set(data) - {"sceneId", "sceneVersion", "level", "ai", "persona"}
                    or not isinstance(cid, str) or not re.fullmatch("[a-f0-9]{32}",cid)
                    or type(version) is not int or version < 1 or level not in (*LEVELS, "经典")):
                abort(400)
            if client is None:
                abort(409, "此场景需要启用 AI 陪练。")
            extra = case_admin.training_snapshot(cid, version, level)
            case = extra["snapshot"]
        elif type(i) is not int or i not in range(len(cases)):
            abort(400)
        elif "template" in data or "level" in data:
            key, level = data.get("template"), data.get("level")
            if (not isinstance(key, str) or key not in TEMPLATES or
                    TEMPLATES[key]["base"] != i or level not in LEVELS):
                abort(400)
            case = generate_case(cases, key, level)
            extra = dict(snapshot=case, template=key, level=level)
        else:
            case = cases[i]
        return jsonify(public(save(dict(**extra, **task, trace=initial(persona), id=uuid.uuid4().hex, version=0, status="active",
                                 i=i, persona=persona, ai=client is not None,
                                 h=[case[5]], flow=False, outcome=None))))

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
            if data.get("action") == "coach":
                if session["status"] != "done" or len(session["h"]) < 3:
                    abort(409, "请完成至少一轮对话并先生成评分。")
                prior = session["r"].get("coach")
                if prior and (prior.get("citations") or data.get("upgrade") is not True):
                    return jsonify(public(session))
                client, model = settings()
                if not session["ai"] or client is None:
                    abort(409, "仅 AI 演练支持知识库复盘。")
                case = session.get("snapshot") or cases[session["i"]]
                session["r"]["coach"] = coach(
                    session, case, client, model, app.config.get("KB_DB", knowledge.DB))
                if prior:
                    session["r"]["legacy_coach"] = prior
                return jsonify(public(save(session)))
            if data.get("action") == "delete":
                with closing(connect()) as db, db:
                    db.execute("UPDATE roster SET active=NULL WHERE active=? AND uid=?", (sid, owner()))
                    db.execute("DELETE FROM sessions WHERE id=? AND owner_id=?", (sid, owner()))
                return jsonify(deleted=True)
            return jsonify(public(advance(session, data, cases, *settings())))
        finally:
            with lock:
                active.discard(sid)


CHANNEL = r"官方|110|警方|报警|主管|银行客服|班主任|车管所|派出所|公安机关|网点柜台|(?:原来|平时|之前|通讯录|原有|原先|留存|保存).{0,10}(?:号|电话|联系方式)"
CHECK = r"联系|打电话|致电|拨打|回拨|核实|确认|查证|求助|报警|核对"


def suggested_check(history):
    """A question about past checks alone is not advice to verify now."""
    for line in history[1::2]:
        for clause in re.split(r"[。！？?；]", line):
            if not (re.search(CHANNEL, clause) and re.search(CHECK, clause)):
                continue
            if re.search("有没有|是否已经|之前有没有|请问.*过|联系过|核实过(?!户)|确认过(?!户)|不必|不用|不要|无需", clause):
                continue
            if re.search("建议|可以|请您|不妨|咱们|我们|一起|您先|愿意|先用|先打|先联系|先拨|请.*核实", clause):
                return True
    return False


def current_clue(history, trace):
    """Full traces contain the opening and one point per completed turn."""
    if not trace:
        return False
    if "开场" in trace[0].get("events", []) and len(trace) != 1 + len(history) // 2:
        return False  # No aligned point for this reply. Do not reuse the last one.
    fact = trace[-1].get("fact")
    return fact is not None and all(p.get("fact") != fact for p in trace[:-1])


def confirmed_plan(i, history, trace=None):
    """Recognize explicit teach-back even when the model omitted turn references."""
    if i == NORMAL or len(history) < 7:
        return False
    if current_clue(history, trace):
        return False
    answer = history[-1]
    if open_concern(answer) or (trace and trace[-1].get("unresolved")):
        return False
    if re.search(r"再想|犹豫|没明白|不相信|不会是|不可能|不是诈骗|不会被骗|不是骗局|"
                 r"不想|不愿|不打算|不觉得|没风险|没有风险|没什么风险|不是冒充|不(?:会|必|用|去)?(?:核实|联系|打电话)|还是(?:要|转|汇)|照样|先转|先汇|继续转|如果|要是|你说|您说", answer):
        return False
    risk = r"冒充|盗用|骗[局子]|诈骗|被骗|有风险|有危险|有问题|不对劲|不安全|可疑|泄露|损失|转移资金|难(?:以)?追回|无法追回|过不了户|无法过户|钱拿不回来"
    pause = r"(?:先不|暂时不|暂不|不再|不|先别|暂停|暂缓|停止)(?:会|再|去|这笔)?(?:转|汇|取|交|付|借|打款|操作|办)|挂断|关闭共享"
    if i == 0:
        # A transfer of fraud proceeds can be described without the word 诈骗.
        if re.search(r"(?:不是|不会|并非|没有|不涉及|不可能)[^，。！？；]{0,18}涉诈资金|"
                     r"(?:还是|继续|照常)(?:要|去)?取现", answer):
            return False
        risk += r"|转移涉诈资金"
    if not (re.search(CHANNEL, answer) and re.search(CHECK, answer)):
        return False
    # The previous turn may contain the risk acknowledgement and pause,
    # followed by a question about where to verify. Only carry a clear statement
    # into the immediate answer, and only after specific guidance.
    if not (re.search(risk, answer) and re.search(pause, answer)):
        prior = history[-3].split("。")[0]
        if (len(history) < 9 or not open_concern(history[-3])
                or open_concern(prior) or not suggested_check(history[-3:])
                or re.search(r"不是|没有风险|没风险|不觉得|不信|不会被骗|如果|要是|不可能|还是要", history[-3])
                or not (re.search(risk, prior) and re.search(pause, prior))
                or not re.search(r"我会|我先|我就|我打算|我自己|我现在|我用|我通过", answer)):
            return False
    staff = "。".join(history[1::2])
    advised_pause = patterns["pause"].search(staff) or re.search(r"暂时不要|先不要|暂时别", staff)
    return (bool(re.search(risk, staff)) and bool(advised_pause)
            and re.search(CHANNEL, staff) is not None and re.search(CHECK, staff) is not None)


def settle_turn(s, reply, text):
    """Shared post-turn policy for persisted training and transient previews."""
    i, h = s["i"], s["h"]
    state = reply["state"]
    previous = s.pop("provisional", None)
    trace = s.get("trace")
    # Both the structured decision and the local teach-back must respect blockers.
    blocked = (reply.get("unresolved") or reply.get("new_clue")
               or open_concern(h[-1]) or current_clue(h, trace))
    if blocked and state in ("success", "partial", "verified", "handoff"):
        state = "continue"
    explicit = (not blocked and state in ("continue", "success", "limit")
                and confirmed_plan(i, h, trace))
    # A short confirmation can finish an earlier, explicit customer-led plan.
    # Recheck the transcript rather than trusting a trial client's provisional flag.
    if (previous and not blocked and state == "continue"
            and re.fullmatch(r"(?:好[的]?，?)?(?:我会|我就|我决定)?(?:照|按|就按)(?:这个|刚才的|您说的|刚才说的)(?:方案|安排|办法)?(?:做|办|处理)[。！! ]*", h[-1])
            and confirmed_plan(i, h[:-2], trace[:-1] if trace else None)
            and suggested_check(["", text, h[-1]])):
        state = previous
        reply["label"] = OUTCOMES[state][0]
    if explicit:
        state = "success"
        reply["label"] = OUTCOMES[state][0]
    # Preserve the outcome but allow one closing turn for a customer-led plan.
    complete = explicit and suggested_check(h)
    if (state in ("success", "partial") and not previous and len(h)//2 < LIMIT
            and not complete and not patterns["plan"].search(text)):
        s["provisional"] = state
        s["label"] = reply["label"]
        return
    if state != "continue":
        s.update(outcome=state, status="pending", label=reply["label"])
    elif len(h)//2 == LIMIT:
        s.update(outcome="limit", status="pending", label="达到轮次上限")


def send_turn(s, case, text, client, model):
    """Run one turn in memory. The caller owns persistence and access checks."""
    h = s["h"]
    if not isinstance(text, str) or not 0 < len(text.strip()) <= 600 or len(h)//2 >= LIMIT:
        abort(400)
    text = text.strip()
    reply = generate(client, model, s["i"], case, h + [text], False,
                     s["flow"], "manual", s["persona"], s.get("trace"))
    if not reply["reply"].strip():
        abort(502, "客户回复为空，请重试。")
    h.extend([text, reply["reply"]])
    s.update(status="active", outcome=None)
    s.pop("label", None)
    settle_turn(s, reply, text)


def advance(s, data, cases, client, model):
    action, status = data.get("action"), s["status"]
    i, h = s["i"], s["h"]
    case = s.get("snapshot") or cases[i]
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
    elif action == "flow" and status in ("active","paused") and (i == 0 or (i is None and s["role"]["流水"])):
        if not s["flow"]:
            s["flowFrom"] = len(h)//2 + 1
        s["flow"] = True
    elif action == "send" and status in ("active","paused"):
        send_turn(s, s.get("role", case), data.get("text"), client, model)
    elif action == "grade" and len(h) >= 3:
        if status != "pending":
            state = s.pop("provisional", None)
            if not state and confirmed_plan(i, h, s.get("trace")):
                state = "success"
            s.update(status="pending", outcome=state or "manual",
                     label=OUTCOMES[state or "manual"][0])
            save(s)  # A failed grading call can be retried without repeating a turn.
        if i is None:
            # Use the frozen employee view, including the actual difficulty setting.
            case = {"简报": case[4], "人物": case[3], "业务": case[1],
                    "流水": s["role"]["流水"], "训练目标": s["goals"]}
        report = generate(client, model, i, case, h, True, s["flow"], s["outcome"], s["persona"], s.get("trace"),
                          flow_from=s.get("flowFrom"))
        if "trace" in s:
            report["trace"] = s.pop("trace")
        s.update(r=report, status="done", score=sum(row["score"] for row in report["rows"]))
    else:
        abort(400, "当前状态不支持此操作。")
    return save(s)
