"""Local accounts and revocable sessions for Fraud Coach."""
import hashlib
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from getpass import getpass

import click
from flask import (abort, current_app, g, jsonify, redirect, render_template,
                   request)
from werkzeug.security import check_password_hash, generate_password_hash

COOKIE = "fc_login"
LIFETIME = 8 * 3600
SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
 id TEXT PRIMARY KEY, name TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('admin','employee')));
CREATE TABLE IF NOT EXISTS logins(
 digest TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS invitations(
 digest TEXT PRIMARY KEY, issuer TEXT NOT NULL REFERENCES users(id), expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS disabled_users(
 user_id TEXT PRIMARY KEY REFERENCES users(id));
CREATE TABLE IF NOT EXISTS password_resets(
 user_id TEXT PRIMARY KEY REFERENCES users(id), digest TEXT NOT NULL UNIQUE, expires INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS attempts(ip TEXT NOT NULL, ts INTEGER NOT NULL);
"""


@contextmanager
def database():
    db = sqlite3.connect(current_app.config["TRAINING_DB"])
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript(SCHEMA)
        with db:
            yield db
    finally:
        db.close()


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def identity():
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    with database() as db:
        return db.execute("""SELECT u.id,u.name,u.role FROM users u JOIN logins l
            ON l.user_id=u.id WHERE l.digest=? AND l.expires>? AND u.id NOT IN (SELECT user_id FROM disabled_users)""",
                          (digest(token), time.time())).fetchone()


def validate(name, password):
    if not re.fullmatch(r"[a-z0-9_\-\u4e00-\u9fff]{3,32}", name):
        return "账号需为 3–32 个汉字、字母、数字、下划线或短横线。"
    if not 10 <= len(password) <= 128 or not password.strip():
        return "密码需为 10–128 个字符，不能全为空格。"


def add_user(db, name, password, role):
    db.execute("INSERT INTO users VALUES(?,?,?,?)",
               (secrets.token_hex(16), name, generate_password_hash(password), role))


def install(app):
    @app.cli.command("create-admin")
    @click.argument("name")
    def create_admin(name):
        """Create an administrator locally without exposing a password in shell history."""
        name = name.strip().lower()
        password = getpass("管理员密码（至少 10 位，输入不显示）: ")
        error = validate(name, password)
        if error:
            raise click.ClickException(error)
        if getpass("再次输入密码: ") != password:
            raise click.ClickException("两次密码不一致。")
        try:
            with database() as db:
                add_user(db, name, password, "admin")
        except sqlite3.IntegrityError:
            raise click.ClickException("账号已存在。")
        click.echo("管理员已创建，请登录后生成员工邀请码。")

    @app.before_request
    def require_login():
        if request.endpoint in ("login", "signup", "reset") or request.path == "/static/style.css":
            return
        g.user = identity()
        if not g.user:
            if request.method == "GET" and request.path in (
                    "/", "/tasks", "/admin", "/admin/cases", "/knowledge", "/static/index.html", "/static/knowledge.html"):
                return redirect("/login")
            abort(401, "请重新登录。")

    @app.after_request
    def protect(response):
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.get("/auth/me")
    def me():
        return jsonify(name=g.user["name"], role=g.user["role"])

    @app.post("/auth/invite")
    def invite():
        if g.user["role"] != "admin":
            abort(403, "仅管理员可生成邀请码。")
        code = secrets.token_urlsafe(12)
        with database() as db:
            db.execute("DELETE FROM invitations WHERE expires<=?", (time.time(),))
            db.execute("INSERT INTO invitations VALUES (?,?,?)",
                       (digest(code), g.user["id"], int(time.time()) + 86400))
        return jsonify(code=code), 201

    @app.post("/logout")
    def logout():
        with database() as db:
            db.execute("DELETE FROM logins WHERE digest=?", (digest(request.cookies[COOKIE]),))
        response = redirect("/login", 303)
        response.delete_cookie(COOKIE)
        return response

    @app.get("/admin")
    def admin():
        if g.user["role"] != "admin":
            abort(403, "仅管理员可访问管理中心。")
        with database() as db:
            employees = db.execute("""SELECT u.id,u.name,d.user_id IS NULL AS enabled
                FROM users u LEFT JOIN disabled_users d ON u.id=d.user_id
                WHERE u.role='employee' ORDER BY u.name""").fetchall()
        return render_template("admin.html", employees=employees)

    @app.post("/admin/employees/<uid>/<action>")
    def manage_employee(uid, action):
        if g.user["role"] != "admin":
            abort(403, "仅管理员可操作。")
        if action not in ("enable", "disable", "reset"):
            abort(404)
        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM users WHERE id=? AND role='employee'", (uid,)).fetchone():
                abort(404, "未找到该员工。")
            if action == "enable":
                db.execute("DELETE FROM disabled_users WHERE user_id=?", (uid,))
                return jsonify(enabled=True)
            if action == "disable":
                db.execute("INSERT OR IGNORE INTO disabled_users VALUES(?)", (uid,))
                db.execute("DELETE FROM logins WHERE user_id=?", (uid,))
                db.execute("DELETE FROM password_resets WHERE user_id=?", (uid,))
                return jsonify(enabled=False)
            if db.execute("SELECT 1 FROM disabled_users WHERE user_id=?", (uid,)).fetchone():
                abort(409, "请先启用员工账号。")
            code = secrets.token_urlsafe(16)
            db.execute("INSERT OR REPLACE INTO password_resets VALUES(?,?,?)",
                       (uid, digest(code), int(time.time()) + 1800))
            return jsonify(code=code), 201

    @app.route("/login", methods=["GET", "POST"])
    @app.route("/register", methods=["GET", "POST"], endpoint="signup")
    @app.route("/reset", methods=["GET", "POST"], endpoint="reset")
    def login():
        reset = request.endpoint == "reset"
        signup = request.endpoint == "signup"
        name = request.form.get("name", "").strip().lower()

        def page(error="", status=200):
            return render_template("login.html", signup=signup, reset=reset, name=name, error=error), status

        if request.method == "GET":
            return page()
        now = int(time.time())
        password = request.form.get("password", "")
        with database() as db:
            db.execute("DELETE FROM attempts WHERE ts<=?", (now - 60,))
            count = db.execute("SELECT count(*) FROM attempts WHERE ip=?",
                               (request.remote_addr,)).fetchone()[0]
            if count >= 10:
                return page("操作过于频繁，请一分钟后再试。", 429)
            attempt = db.execute("INSERT INTO attempts VALUES(?,?)", (request.remote_addr, now)).lastrowid
        if signup or reset:
            error = validate(name, password)
            if error:
                return page(error, 400)
            if request.form.get("confirm") != password or "role" in request.form:
                return page("请核对账号信息和两次输入的密码。", 400)
            code = request.form.get("invite", "").strip()
            if reset:
                with database() as db:
                    db.execute("BEGIN IMMEDIATE")
                    found = db.execute("""SELECT u.id FROM password_resets r JOIN users u ON u.id=r.user_id
                        WHERE u.name=? AND u.role='employee' AND r.digest=? AND r.expires>?
                        AND u.id NOT IN (SELECT user_id FROM disabled_users)""",
                        (name, digest(code), time.time())).fetchone()
                    if not found:
                        return page("账号或重置码无效，请联系管理员。", 400)
                    uid = found["id"]
                    db.execute("UPDATE users SET password_hash=? WHERE id=?",
                               (generate_password_hash(password), uid))
                    db.execute("DELETE FROM logins WHERE user_id=?", (uid,))
                    db.execute("DELETE FROM password_resets WHERE user_id=?", (uid,))
                return redirect("/login?changed=1", 303)
            try:
                with database() as db:
                    if not db.execute("DELETE FROM invitations WHERE digest=? AND expires>?",
                                      (digest(code), now)).rowcount:
                        return page("邀请码无效、已使用或已过期。", 400)
                    add_user(db, name, password, "employee")
            except sqlite3.IntegrityError:
                return page("账号已存在，请换一个账号。", 409)
            return redirect("/login?registered=1", 303)

        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            user = db.execute("""SELECT * FROM users WHERE name=?
                AND id NOT IN (SELECT user_id FROM disabled_users)""", (name,)).fetchone()
            if not user or not check_password_hash(user["password_hash"], password):
                return page("账号或密码错误，请重试。", 401)
            token = secrets.token_urlsafe(32)
            db.execute("DELETE FROM logins WHERE expires<=? OR digest=?",
                       (now, digest(request.cookies.get(COOKIE, ""))))
            db.execute("INSERT INTO logins VALUES(?,?,?)",
                       (digest(token), user["id"], now + LIFETIME))
            db.execute("DELETE FROM attempts WHERE rowid=?",
                       (attempt,))
        response = redirect("/", 303)
        response.set_cookie(COOKIE, token, max_age=LIFETIME, httponly=True,
                            secure=request.is_secure, samesite="Strict")
        return response
