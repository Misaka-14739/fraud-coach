"""Task rosters and score receipts. Private transcripts stay in sessions."""
import csv
import io
import json
import time
import uuid
from contextlib import closing
from datetime import datetime, timezone, timedelta

from flask import abort, g, render_template, request, Response
from pydantic import Field, ValidationError

import case_admin
from case_engine import TEMPLATES, LEVELS
from rubric import CAPS

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks(
 id TEXT PRIMARY KEY,title TEXT NOT NULL,scene TEXT NOT NULL,config TEXT NOT NULL,
 deadline INTEGER NOT NULL,threshold INTEGER NOT NULL,created INTEGER NOT NULL,
 creator TEXT NOT NULL,closed INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS tasks_created ON tasks(created);
CREATE TABLE IF NOT EXISTS roster(
 task TEXT NOT NULL,uid TEXT NOT NULL,active TEXT UNIQUE,PRIMARY KEY(task,uid));
CREATE INDEX IF NOT EXISTS roster_user ON roster(uid);
CREATE TABLE IF NOT EXISTS task_scores(
 sid TEXT PRIMARY KEY,task TEXT NOT NULL,uid TEXT NOT NULL,finished INTEGER NOT NULL,
 score INTEGER NOT NULL,parts TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS task_best ON task_scores(task,uid,score DESC,finished);
CREATE INDEX IF NOT EXISTS scores_time ON task_scores(finished);
CREATE INDEX IF NOT EXISTS task_results ON task_scores(task,uid,finished);
"""
AXES = ["沟通与尊重","事实核查","风险解释","暂缓操作","独立核实与升级","确认行动"]
CST = timezone(timedelta(hours=8))


class Plan(case_admin.StrictInput):
    title: str = Field(min_length=1, max_length=60)
    scene: str = Field(max_length=100)
    level: str
    deadline: int
    threshold: int = Field(ge=0, le=100)
    employees: list[str] | None


def now():
    return int(time.time())


def admin():
    if g.user["role"] != "admin":
        abort(403, "仅管理员可操作。")


def people(db):
    return [dict(r) for r in db.execute("""SELECT id,name FROM users WHERE role='employee'
        AND id NOT IN (SELECT user_id FROM disabled_users) ORDER BY name""")]


def assigned(db, tid, uid):
    row = db.execute("""SELECT t.*,r.active FROM tasks t JOIN roster r ON t.id=r.task
                      WHERE t.id=? AND r.uid=?""", (tid, uid)).fetchone()
    if not row:
        abort(404, "未找到分配给你的任务。")
    return row


def session_config(db, tid):
    if not isinstance(tid, str) or g.user["role"] != "employee":
        abort(403)
    row = assigned(db, tid, g.user["id"])
    if row["closed"] or row["active"]:
        abort(409, "任务已关闭或已有进度，请刷新任务列表。")
    return json.loads(row["config"]), row["title"], row["threshold"]


def record(db, s, first):
    """Called in the same write transaction as the session, including grade retries."""
    tid = s.get("taskId")
    if not tid:
        return
    uid, sid = g.user["id"], s["id"]
    if first:
        session_config(db, tid)
        db.execute("UPDATE roster SET active=? WHERE task=? AND uid=?", (sid, tid, uid))
    elif s["status"] in ("done", "abandoned"):
        changed = db.execute("UPDATE roster SET active=NULL WHERE task=? AND uid=? AND active=?",
                             (tid, uid, sid)).rowcount
        if changed and s["status"] == "done":
            parts = [r["score"] for r in s["r"]["rows"]]
            db.execute("INSERT INTO task_scores VALUES(?,?,?,?,?,?)",
                       (sid, tid, uid, now(), s["score"], json.dumps(parts)))


def pct(n, total):
    return round(100*n/total, 1) if total else None


def dimensions(scenario):
    labels = list(AXES)
    if scenario == 6:
        labels[3] = "业务处理"
    return [dict(name=k, cap=v) for k,v in zip(labels,CAPS)]


def member_status(m, task, first):
    m["late"] = (first if first is not None else now()) > task["deadline"]
    m["passed"] = m["best"] is not None and m["best"] >= task["threshold"]
    m["status"] = ("已完成" if m["best"] is not None else "已关闭" if task["closed"]
                   else "已逾期" if m["late"] else "待完成")


def progress_report(db, task):
    """Aggregate over the full roster, then fetch only the requested staff page."""
    args = request.args
    groups = {"all": "1", "passed": "a.best>=:cut", "failed": "a.best<:cut",
              "pending": "a.best IS NULL"}
    group = args.get("group", "all")
    page = args.get("staffPage", 1, type=int)
    if group not in groups or not page or page < 1:
        abort(400, "请检查员工状态和页码。")
    params = dict(tid=task["id"], cut=task["threshold"], q=args.get("employee","").strip())
    # Break ties by first completion, matching CSV and individual reports.
    totals = ", ".join(f"sum(parts->>{i}) AS dim{i}" for i in range(len(CAPS)))
    stats = db.execute(f"""WITH ranked AS (
        SELECT uid,score,parts,row_number() OVER (
            PARTITION BY uid ORDER BY score DESC,finished,rowid) AS pos
        FROM task_scores WHERE task=:tid)
        SELECT count(*) AS total,count(score) AS done,count(CASE WHEN score>=:cut THEN 1 END) AS passed,
               sum(score) AS points,{totals}
        FROM roster r LEFT JOIN ranked b ON b.uid=r.uid AND b.pos=1
        WHERE r.task=:tid""",params).fetchone()
    total, done, passed = stats["total"], stats["done"], stats["passed"]
    source = """ FROM roster r JOIN users u ON r.uid=u.id
        LEFT JOIN (SELECT uid,max(score) AS best,min(finished) AS first,count(*) AS n
            FROM task_scores WHERE task=:tid GROUP BY uid) a ON r.uid=a.uid
        WHERE r.task=:tid AND instr(lower(u.name),lower(:q))>0 AND """ + groups[group]
    if params["q"]:
        matched = db.execute("SELECT count(*)" + source,params).fetchone()[0]
    else:
        matched = dict(all=total,passed=passed,failed=done-passed,pending=total-done)[group]
    page = min(page, max(1, (matched+9)//10))
    params["offset"] = (page-1)*10
    rows = db.execute("""WITH page AS (SELECT r.uid,u.name,r.active,a.best,a.first,coalesce(a.n,0) AS n
        """ + source + """ ORDER BY u.name,r.uid LIMIT 10 OFFSET :offset)
        SELECT p.uid,p.name,p.best,p.first,p.n AS count,s.payload->>'$.status' AS state,
               d.user_id IS NOT NULL AS disabled FROM page p
        LEFT JOIN sessions s ON s.id=p.active LEFT JOIN disabled_users d ON d.user_id=p.uid
        ORDER BY p.name,p.uid""",params)
    members = [dict(r) for r in rows]
    for m in members:
        member_status(m,task,m["first"])
    axes = [pct(stats[f"dim{i}"] or 0,cap*done) for i,cap in enumerate(CAPS)]
    return task_summary(db,task,members,total,done,passed,stats["points"],axes,
                        matched=matched,staffPage=page)


def report(db, task, uid=None):
    tid = task["id"]
    members = {}
    for r in db.execute("""SELECT r.uid,u.name,r.active,s.payload->>'$.status' AS state,
            d.user_id IS NOT NULL AS disabled FROM roster r JOIN users u ON u.id=r.uid
            LEFT JOIN disabled_users d ON d.user_id=u.id LEFT JOIN sessions s ON s.id=r.active
            WHERE r.task=? AND (? IS NULL OR r.uid=?) ORDER BY u.name""", (tid, uid, uid)):
        members[r["uid"]] = dict(name=r["name"], active=r["active"], state=r["state"],
                                  disabled=r["disabled"], attempts=[], best=None, report=None)
    for r in db.execute("""SELECT a.*,s.id AS report FROM task_scores a
            LEFT JOIN sessions s ON s.id=a.sid WHERE a.task=? AND (? IS NULL OR a.uid=?)
            ORDER BY a.finished,a.rowid""", (tid, uid, uid)):
        m = members[r["uid"]]
        parts = json.loads(r["parts"])
        m["attempts"].append(dict(score=r["score"], at=r["finished"], parts=parts))
        if m["best"] is None or r["score"] > m["best"]:
            m.update(best=r["score"], parts=parts, report=r["report"])
    rows = list(members.values())
    done = [m for m in rows if m["best"] is not None]
    for m in rows:
        if not uid:
            m.pop("active")
            m.pop("report")
        member_status(m,task,m["attempts"][0]["at"] if m["attempts"] else None)
    axes = [pct(sum(m["parts"][i] for m in done), cap*len(done)) for i,cap in enumerate(CAPS)]
    passed = sum(m["passed"] for m in done)
    return task_summary(db,task,rows,len(rows),len(done),passed,sum(m["best"] for m in done),axes)


def task_summary(db,task,rows,total,done,passed,points,axes,**extra):
    tid = task["id"]
    config = json.loads(task["config"])
    available = ("sceneId" not in config or
                 case_admin.publication(db, config["sceneId"])["live"] == config["sceneVersion"])
    dims = dimensions(config.get("i"))
    return dict(id=tid,created=task["created"],title=task["title"],scene=task["scene"],deadline=task["deadline"],
                threshold=task["threshold"],closed=bool(task["closed"]),ai=config["ai"],
                available=available, members=rows,total=total,done=done,passed=passed,**extra,
                completion=pct(done,total), passRate=pct(passed,done),
                average=round(points/done,1) if done else None,
                dimensions=dims, axes=dict(zip((d["name"] for d in dims),axes)))


def export(data):
    stream = io.StringIO()
    writer = csv.writer(stream)
    def stamp(ts):
        return datetime.fromtimestamp(ts,CST).strftime("%Y-%m-%d %H:%M:%S")
    def safe(value):
        return "'"+value if value.lstrip().startswith(("=", "+", "-", "@")) else value
    writer.writerow(["任务","场景","截止时间（北京时间）","及格线","员工","状态","首次完成",
                     "是否超时","最高分","是否达标","历次得分",*data["axes"]])
    for m in data["members"]:
        a = m["attempts"]
        writer.writerow([safe(data["title"]),safe(data["scene"]),stamp(data["deadline"]),
                         data["threshold"],safe(m["name"]),m["status"],stamp(a[0]["at"]) if a else "",
                         "是" if m["late"] else "否",m["best"],("是" if m["passed"] else "否") if a else "",
                         " → ".join(str(x["score"]) for x in a),*m.get("parts",[""]*6)])
    return Response("\ufeff"+stream.getvalue(),content_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition":f'attachment; filename="training-{data["id"]}.csv"'})


def task_list(db):
    args = request.args
    where, params = [], []
    query = args.get("q", "").strip()
    if query:
        where.append("instr(lower(title || ' ' || scene),lower(?))>0")
        params.append(query)
    if args.get("status") in ("open", "closed"):
        where.append("closed=?")
        params.append(int(args["status"] == "closed"))
    try:
        page = max(1, int(args.get("page", 1)))
        if args.get("published"):
            day = datetime.strptime(args["published"], "%Y-%m-%d").replace(tzinfo=CST)
            start = int(day.timestamp())
            where.append("created>=? AND created<?")
            params.extend([start, start + 86400])
    except (ValueError, OverflowError, OSError):
        abort(400, "请检查发布日期和页码。")
    clause = " WHERE " + " AND ".join(where) if where else ""
    total = db.execute("SELECT count(*) FROM tasks" + clause, params).fetchone()[0]
    page = min(page, max(1, (total + 9)//10))
    rows = db.execute("""SELECT id,title,scene,created,deadline,closed,threshold,
        (SELECT count(*) FROM roster WHERE task=t.id) AS total,
        (SELECT count(DISTINCT uid) FROM task_scores WHERE task=t.id) AS done
        FROM tasks t""" + clause + " ORDER BY created DESC,rowid DESC LIMIT 10 OFFSET ?",
        [*params, (page-1)*10])
    return dict(items=[dict(r) for r in rows], total=total, page=page)


def register(app, cases, settings, connect):
    def catalog():
        items = {key:(t["title"],dict(template=key,i=t["base"])) for key,t in TEMPLATES.items()}
        for s in case_admin.published_catalog().get_json():
            key = f'case/{s["id"]}/{s["version"]}'
            items[key] = (f'{s["title"]} · v{s["version"]}',dict(sceneId=s["id"],sceneVersion=s["version"]))
        return items

    @app.get("/tasks")
    def task_page():
        return render_template("tasks.html")

    @app.get("/api/tasks/pending")
    def pending_tasks():
        with closing(connect()) as db:
            row = db.execute("""SELECT COUNT(*) AS count, SUM(t.deadline < ?) AS overdue
                FROM tasks t JOIN roster r ON t.id=r.task
                WHERE r.uid=? AND t.closed=0 AND NOT EXISTS
                  (SELECT 1 FROM task_scores a WHERE a.task=t.id AND a.uid=r.uid)""",
                             (now(),g.user["id"])).fetchone()
            return dict(count=row["count"],overdue=row["overdue"] or 0)

    @app.get("/api/tasks/history")
    def history():
        admin()
        args = request.args
        conditions, params = [], []
        for field, column in (("employee", "u.name"), ("title", "t.title || ' ' || t.scene")):
            value = args.get(field, "").strip()
            if value:
                conditions.append(f"instr(lower({column}),lower(?))>0")
                params.append(value)
        for field, column in (("task", "a.task"), ("uid", "a.uid")):
            if args.get(field):
                conditions.append(column + "=?")
                params.append(args[field])
        try:
            page = int(args.get("page", 1))
            if not 1 <= page <= 10**9:
                raise ValueError
            if args.get("score"):
                score = int(args["score"])
                if not 0 <= score <= 100:
                    raise ValueError
                conditions.append("a.score=?")
                params.append(score)
            for field, op, offset in (("start", ">=", 0), ("end", "<", 86400)):
                if args.get(field):
                    day = datetime.strptime(args[field], "%Y-%m-%d").replace(tzinfo=CST)
                    conditions.append("a.finished" + op + "?")
                    params.append(int(day.timestamp()) + offset)
        except (ValueError, OverflowError, OSError):
            abort(400, "请检查日期、分数和页码。")
        if args.get("start") and args.get("end") and args["start"] > args["end"]:
            abort(400, "开始日期不能晚于结束日期。")
        source = """ FROM task_scores a JOIN tasks t ON t.id=a.task
                     JOIN users u ON u.id=a.uid"""
        if conditions:
            source += " WHERE " + " AND ".join(conditions)
        with closing(connect()) as db:
            db.execute("BEGIN")
            total = db.execute("SELECT count(*)" + source, params).fetchone()[0]
            rows = db.execute("""SELECT u.name,t.title,t.scene,t.threshold,t.closed,
                t.config->>'$.i' AS scenario,a.finished AS at,a.score,a.parts,
                (SELECT count(*) FROM task_scores b WHERE b.task=a.task AND b.uid=a.uid
                 AND (b.finished,b.rowid)<=(a.finished,a.rowid)) AS ordinal,
                (SELECT max(b.score) FROM task_scores b WHERE b.task=a.task AND b.uid=a.uid) AS best
                """ + source + " ORDER BY a.finished DESC,a.rowid DESC LIMIT 10 OFFSET ?",
                [*params, (page-1)*10])
            records = []
            for row in rows:
                item = dict(row)
                item["dimensions"] = dimensions(item.pop("scenario"))
                try:
                    item["parts"] = json.loads(item["parts"])
                except ValueError:
                    item["parts"] = None
                records.append(item)
            return dict(total=total, records=records)

    @app.get("/api/tasks")
    def tasks():
        manager = g.user["role"] == "admin"
        uid = None if manager else g.user["id"]
        editor = manager and request.args.get("view") not in ("detail","list","overview")
        choices = catalog() if editor else {}
        with closing(connect()) as db:
            db.execute("BEGIN")
            view = request.args.get("view") if manager else None
            listing = None
            index = []
            if view == "editor":
                tasks = []
            elif view == "list":
                listing = task_list(db)
                tasks = []
            elif view == "detail":
                task = db.execute("SELECT * FROM tasks WHERE id=?", (request.args.get("task"),)).fetchone()
                if not task:
                    abort(404, "未找到该培训任务。")
                tasks = [progress_report(db, task)]
            else:
                rows = db.execute("""SELECT * FROM tasks WHERE ? IS NULL OR id IN
                    (SELECT task FROM roster WHERE uid=?) ORDER BY closed,created DESC,rowid DESC""",(uid,uid))
                if manager and request.args.get("view") == "overview":
                    rows = list(rows)
                    selected = next((t for t in rows if t["id"] == request.args.get("task")), rows[0] if rows else None)
                    tasks = [progress_report(db, selected)] if selected else []
                    index = [dict(id=t["id"], title=t["title"], closed=t["closed"]) for t in rows]
                else:
                    tasks = [report(db,t,uid) for t in rows]
                    index = []
            return dict(manager=manager,ai=settings()[0] is not None,
                        employees=people(db) if editor else [],
                        scenes=[dict(key=k,title=v[0]) for k,v in choices.items()],
                        tasks=tasks, index=index, listing=listing)

    @app.post("/api/tasks")
    def create_task():
        admin()
        try:
            plan = Plan.model_validate(request.get_json())
        except ValidationError:
            abort(422,"请填写任务名称、场景、截止时间和 0 至 100 的整数及格线。")
        if plan.level not in LEVELS or not now() < plan.deadline < 253402271999:
            abort(422,"请选择有效难度和未来的截止时间。")
        choice = catalog().get(plan.scene)
        if not choice:
            abort(409,"场景已变更，请刷新。")
        title, cfg = choice
        cfg.update(level=plan.level,persona="平和",ai=settings()[0] is not None)
        if "sceneId" in cfg and not cfg["ai"]:
            abort(409,"固定场景需要启用 AI。")
        tid = uuid.uuid4().hex
        with closing(connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if "sceneId" in cfg and case_admin.publication(db,cfg["sceneId"])["live"] != cfg["sceneVersion"]:
                abort(409,"场景已变更，请刷新。")
            enabled = {p["id"] for p in people(db)}
            ids = enabled if plan.employees is None else set(plan.employees)
            if not ids or not ids <= enabled:
                abort(422,"请选择至少一位在用员工。")
            db.execute("INSERT INTO tasks VALUES(?,?,?,?,?,?,?,?,0)",
                       (tid,plan.title,title+" · "+plan.level,json.dumps(cfg),plan.deadline,
                        plan.threshold,now(),g.user["id"]))
            db.executemany("INSERT INTO roster(task,uid) VALUES(?,?)",[(tid,u) for u in ids])
        return dict(id=tid),201

    @app.post("/api/tasks/<tid>/close")
    def close_task(tid):
        admin()
        with closing(connect()) as db, db:
            if not db.execute("UPDATE tasks SET closed=1 WHERE id=?", (tid,)).rowcount:
                abort(404)
        return dict(closed=True)

    @app.get("/api/tasks/<tid>/export")
    def download(tid):
        admin()
        with closing(connect()) as db:
            db.execute("BEGIN")
            t = db.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
            if not t:
                abort(404)
            return export(report(db,t))
