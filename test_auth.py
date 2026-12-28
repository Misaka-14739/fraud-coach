import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app
import auth

ORIGIN = {"Origin": "http://localhost"}
PW = "account-test-123"


class AccountTests(unittest.TestCase):
    def setUp(self):
        self.db = Path(self.enterContext(tempfile.TemporaryDirectory()))/"test.sqlite3"
        self.enterContext(patch.dict(app.app.config, TRAINING_DB=self.db))
        self.enterContext(patch.object(app, "client", None))
        self.web = app.app.test_client()
        with patch("auth.getpass", return_value=PW):
            result = app.app.test_cli_runner().invoke(args=["create-admin", "manager"])
            self.assertEqual(result.exit_code, 0, result.output)

    def login(self, name="manager", web=None):
        res = (web or self.web).post("/login", data=dict(name=name,password=PW), headers=ORIGIN)
        self.assertEqual(res.status_code, 303)

    def test_anonymous(self):
        self.assertEqual(self.web.get("/").location, "/login")
        for path in ["/sessions","/case-templates","/static/cases.json","/knowledge/status","/auth/me"]:
            self.assertEqual(self.web.get(path).status_code, 401)
        self.assertEqual(self.web.post("/login", data={}).status_code, 403)
        self.assertEqual(self.web.post("/login", data=dict(name="manager",password="bad"),
                                       headers=ORIGIN).status_code,401)

    def test_revocation(self):
        self.login()
        self.assertEqual(self.web.get("/auth/me").json["role"], "admin")
        token = self.web.get_cookie(auth.COOKIE).value
        self.assertEqual(self.web.post("/logout",headers=ORIGIN).status_code,303)
        self.web.set_cookie(auth.COOKIE,token)
        self.assertEqual(self.web.get("/sessions").status_code,401)

    def test_expiry(self):
        self.login()
        with patch("auth.time.time", return_value=10**10):
            self.assertEqual(self.web.get("/auth/me").status_code,401)

    def test_invitation(self):
        self.login()
        code = self.web.post("/auth/invite",headers=ORIGIN).json["code"]
        new = app.app.test_client()
        def register(**kw):
            data = dict(name="employee", invite=code, password=PW, confirm=PW)
            return new.post("/register",data={**data,**kw},headers=ORIGIN).status_code
        self.assertEqual(register(role="admin"),400)
        self.assertEqual(register(name="manager"),409)
        self.assertEqual(register(),303)
        self.assertEqual(register(name="other"),400)
        self.login("employee",new)
        self.assertEqual(new.get("/auth/me").json["role"],"employee")
        self.assertEqual(new.post("/auth/invite",headers=ORIGIN).status_code,403)

    def test_owner_checks(self):
        with app.app.app_context(), auth.database() as db:
            for name in ["alice","bob"]:
                auth.add_user(db,name,PW,"employee")
        self.login("alice")
        sid = self.web.post("/sessions",headers=ORIGIN,json=dict(
            i=0,persona="平和",ai=False)).json["id"]
        path = "/sessions/"+sid
        for name in ["bob","manager"]:
            other = app.app.test_client()
            self.login(name,other)
            self.assertEqual(other.get("/sessions").json,[])
            self.assertEqual(other.get(path).status_code,404)
            for action in ["delete","send","grade","coach"]:
                self.assertEqual(other.post(path,headers=ORIGIN,
                    json=dict(action=action,version=1)).status_code,404)
        self.assertEqual(self.web.get(path).status_code,200)

    def test_upgrade(self):
        with app.app.app_context(), auth.database() as db:
            db.execute("CREATE TABLE sessions(id TEXT PRIMARY KEY,version INTEGER,updated INTEGER,payload TEXT)")
            db.execute("INSERT INTO sessions VALUES('old',1,1,'{}')")
        self.login()
        self.assertEqual(self.web.get("/sessions").json,[])
        self.assertEqual(self.web.get("/sessions/old").status_code,404)
        with app.app.app_context(), auth.database() as db:
            self.assertEqual(db.execute("SELECT payload FROM sessions WHERE owner_id IS NULL").fetchone()[0],"{}")

    def test_limit(self):
        for _ in range(10):
            self.web.post("/login",headers=ORIGIN,data={"name":"unknown"})
        self.assertEqual(self.web.post("/login",headers=ORIGIN).status_code,429)
