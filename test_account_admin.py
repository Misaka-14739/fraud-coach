import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app
import auth

HEAD = {"Origin": "http://localhost"}
PW = "testing-login-1"
NEW = "testing-new-password"


class Management(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(app.app.config, TRAINING_DB=Path(root)/"test.db"))
        self.enterContext(patch.object(app, "client", None))
        with app.app.app_context(), auth.database() as db:
            auth.add_user(db, "manager", PW, "admin")
            auth.add_user(db, "employee_01", PW, "employee")
            self.ids = dict(db.execute("SELECT name,id FROM users"))
        self.manager = app.app.test_client()
        self.employee = app.app.test_client()
        for web, name in [(self.manager,"manager"), (self.employee,"employee_01")]:
            self.assertEqual(web.post("/login",data=dict(name=name,password=PW),headers=HEAD).status_code,303)
        self.path = "/admin/employees/" + self.ids["employee_01"] + "/"

    def action(self, name):
        return self.manager.post(self.path+name, headers=HEAD)

    def redeem(self, code, name="employee_01"):
        return self.employee.post("/reset", headers=HEAD, data=dict(
            name=name, password=NEW, confirm=NEW, invite=code)).status_code

    def test_permissions(self):
        self.assertEqual(app.app.test_client().get("/admin").location,"/login")
        self.assertEqual(self.employee.get("/admin").status_code,403)
        for action in ["enable","disable","reset"]:
            self.assertEqual(self.employee.post(self.path+action,headers=HEAD).status_code,403)
            self.assertEqual(self.manager.post("/admin/employees/"+self.ids["manager"]+"/"+action,
                                               headers=HEAD).status_code,404)
        self.assertEqual(self.manager.post(self.path+"disable").status_code,403)

    def test_disable_enable(self):
        sid = self.employee.post("/sessions",headers=HEAD,json=dict(i=0,ai=False,persona="平和")).json["id"]
        page = self.manager.get("/admin").get_data(as_text=True)
        self.assertIn("employee_01",page)
        self.assertNotIn(sid,page)
        code = self.action("reset").json["code"]
        self.assertEqual(self.action("disable").status_code,200)
        self.assertEqual(self.employee.get("/sessions").status_code,401)
        self.assertEqual(self.action("reset").status_code,409)
        credentials = dict(name="employee_01",password=PW)
        self.assertEqual(self.employee.post("/login",data=credentials,headers=HEAD).status_code,401)
        self.action("enable")
        self.assertEqual(self.redeem(code),400)
        self.assertEqual(self.employee.get("/sessions").status_code,401)
        self.employee.post("/login",data=credentials,headers=HEAD)
        self.assertEqual(self.employee.get("/sessions").json[0]["id"],sid)
        self.assertEqual(self.manager.get("/sessions").json,[])

    def test_reset(self):
        old = self.action("reset").json["code"]
        code = self.action("reset").json["code"]
        self.assertEqual(self.redeem(old),400)
        self.assertEqual(self.redeem(code,"manager"),400)
        self.assertEqual(self.redeem(code),303)
        self.assertEqual(self.redeem(code),400)
        self.assertEqual(self.employee.get("/sessions").status_code,401)
        for password, expected in [(PW,401),(NEW,303)]:
            self.assertEqual(self.employee.post("/login",headers=HEAD,
                data=dict(name="employee_01",password=password)).status_code,expected)

    def test_expired(self):
        code = self.action("reset").json["code"]
        with patch("auth.time.time",return_value=10**10):
            self.assertEqual(self.redeem(code),400)
