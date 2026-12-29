import csv
import io
import time
import unittest
from unittest.mock import patch

import app
import auth
import test_case_admin as fixtures
import test_published_training as published
from test_case_admin import HEAD


class TaskTests(unittest.TestCase):
    def test_staff_pages(self):
        tid = self.create()
        with app.app.app_context(),auth.database() as db:
            for i in range(25):
                name = f"staff_{i:02}"
                db.execute("INSERT INTO users VALUES (?,?,'unused','employee')",(name,name))
                db.execute("INSERT INTO roster VALUES (?,?,NULL)",(tid,name))
                if i < 23:
                    good = i < 11
                    db.execute("INSERT INTO task_scores VALUES(?,?,?,?,?,?)",
                        (name,tid,name,100,80 if good else 0,
                         "[10,20,20,10,10,10]" if good else "[0,0,0,0,0,0]"))
            db.execute("INSERT INTO task_scores VALUES('retry',?,'staff_00',101,10,'[5,5,0,0,0,0]')",(tid,))
        base = "/api/tasks?view=detail&task="+tid
        def detail(**params):
            data = self.admin.get("/api/tasks",query_string=dict(view="detail",task=tid,**params)).json
            self.assertEqual(data["employees"],[])
            return data["tasks"][0]
        first=detail()
        self.assertEqual((first["total"],first["done"],first["passed"]),(26,23,11))
        self.assertEqual(len(first["members"]),10)
        self.assertEqual(detail(group="passed",employee="STAFF_00")["members"][0]["count"],2)
        last=detail(group="failed",staffPage=2)
        self.assertEqual(last["matched"],12)
        self.assertEqual([m["name"] for m in last["members"]],["staff_21","staff_22"])
        self.assertEqual(detail(group="pending")["matched"],3)
        self.assertEqual(detail(group="failed",employee="staff_00")["matched"],0)
        self.assertEqual(detail(group="pending",staffPage=30)["staffPage"],1)
        self.assertEqual(self.admin.get(base+"&group=bad").status_code,400)
        for k in ("axes","average","completion","passRate"):
            self.assertEqual(last[k],self.stats()[k])
        exported=self.admin.get("/api/tasks/"+tid+"/export").data.decode("utf-8-sig")
        self.assertEqual(len(list(csv.reader(io.StringIO(exported)))),27)

    def test_published_list(self):
        ids = [self.create(title=f"专项培训 {i}") for i in range(12)]
        with app.app.app_context(), auth.database() as db:
            db.execute("UPDATE tasks SET created=57600")
            db.execute("UPDATE tasks SET closed=1 WHERE id=?", (ids[-1],))
            db.execute("UPDATE tasks SET created=57599 WHERE id=?", (ids[0],))
        path = "/api/tasks?view=list"
        result = self.admin.get(path).json["listing"]
        self.assertEqual([x["id"] for x in result["items"]], ids[::-1][:10])
        self.assertEqual(result["total"],12)
        self.assertEqual(self.admin.get(path+"&page=2").json["listing"]["items"][-1]["id"],ids[0])
        filtered = self.admin.get(path+"&q=专项&published=1970-01-02&status=closed").json["listing"]
        self.assertEqual([r["id"] for r in filtered["items"]],[ids[-1]])
        self.assertEqual(self.admin.get(path+"&q=不存在").json["listing"]["total"],0)
        self.assertIsNone(self.other.get(path).json["listing"])
        detail = "/api/tasks?view=detail&task="
        self.assertEqual(self.admin.get(detail+"missing").status_code,404)
        self.assertEqual(self.admin.get(detail+ids[4]).json["tasks"][0]["id"],ids[4])

    def test_history(self):
        tid = self.create()
        self.create(title="另一项")
        with app.app.app_context(), auth.database() as db:
            db.executemany("INSERT INTO task_scores VALUES (?,?,?,?,?,?)", [
                (str(i),tid,"employee",86400-28800+i,90 if i==0 else 10,
                 "[15,25,20,10,15,5]" if i==0 else "[5,5,0,0,0,0]") for i in range(12)])
        base = "/api/tasks/history"
        self.assertEqual(self.staff.get(base).status_code,403)
        self.assertEqual(self.admin.get(base+"?score=101").status_code,400)
        self.assertEqual(self.admin.get(base+"?employee=%25").json["total"],0)
        self.assertEqual(self.admin.get(base+"?end=1970-01-01").json["total"],0)
        result = self.admin.get(base,query_string=dict(employee="EMP",title="取现",score=10,
            start="1970-01-02",end="1970-01-02",page=2)).json
        self.assertEqual(result["total"],11)
        self.assertEqual(len(result["records"]),1)
        item = result["records"][0]
        self.assertEqual((item["ordinal"],item["best"],item["parts"]),(2,90,[5,5,0,0,0,0]))
        self.assertNotIn("sid",item)
        data = self.admin.get("/api/tasks?view=overview&task="+tid).json
        self.assertEqual(len(data["index"]),2)
        self.assertEqual(len(data["tasks"]),1)
        self.assertEqual(data["tasks"][0]["members"][0]["count"],12)
        self.assertEqual(data["tasks"][0]["average"],90)

    def setUp(self):
        fixtures.DraftTests.setUp(self)
        self.enterContext(patch.object(app, "client", None))
        self.other = app.app.test_client()
        with app.app.app_context(), auth.database() as db:
            db.execute("INSERT INTO users VALUES ('second','second','unused','employee')")
            db.execute("INSERT INTO logins VALUES (?,'second',?)", (auth.digest('second'),10**10))
            self.other.set_cookie(auth.COOKIE, 'second')
        self.plan = dict(title="取现演练", threshold=80, employees=["employee"], scene="cash",
                         level="中级", deadline=int(time.time())+500)

    def create(self, **changes):
        r = self.admin.post("/api/tasks", json={**self.plan,**changes}, headers=HEAD)
        self.assertEqual(r.status_code, 201, r.json)
        return r.json["id"]

    def start(self, tid):
        r = self.staff.post("/sessions",json=dict(taskId=tid),headers=HEAD)
        self.assertEqual(r.status_code, 200, r.json)
        return r.json

    def act(self, s, action):
        r = self.staff.post("/sessions/"+s["id"],headers=HEAD,
                            json=dict(version=s["version"],action=action,text="请问取现用途？"))
        self.assertEqual(r.status_code,200,r.json)
        return r.json

    def stats(self):
        return self.admin.get("/api/tasks").json["tasks"][0]

    def test_roles(self):
        self.assertEqual(app.app.test_client().get("/api/tasks").status_code,401)
        self.assertEqual(self.staff.post("/api/tasks",json=self.plan,headers=HEAD).status_code,403)
        self.assertEqual(self.admin.post("/api/tasks",json=self.plan).status_code,403)
        tid=self.create()
        path="/api/tasks/"+tid
        self.assertEqual(self.staff.get(path+"/export").status_code,403)
        self.assertEqual(self.staff.post(path+"/close",headers=HEAD).status_code,403)
        self.assertEqual(self.other.get("/api/tasks").json["tasks"],[])
        self.assertEqual(self.other.post("/sessions",headers=HEAD,json={"taskId":tid}).status_code,404)
        r=self.staff.post("/sessions",headers=HEAD,json=dict(taskId=tid,score=100,i=5))
        self.assertEqual(r.status_code,400)
        self.assertNotIn("second",str(self.staff.get("/api/tasks").json))

    def test_validation(self):
        for change in [dict(employees=[]), dict(employees=["admin"]),dict(deadline=0),
                       dict(threshold=101),dict(threshold=True),dict(title=" "),dict(level="未知")]:
            r=self.admin.post("/api/tasks",json={**self.plan,**change},headers=HEAD)
            self.assertEqual(r.status_code,422)
        self.assertEqual(self.admin.get("/api/tasks").json["tasks"],[])

    def test_roster(self):
        with app.app.app_context(), auth.database() as db:
            db.execute("INSERT INTO disabled_users VALUES ('second')")
        self.create(employees=None)
        with app.app.app_context(), auth.database() as db:
            db.execute("DELETE FROM disabled_users")
        self.assertEqual(self.stats()["total"],1)
        self.assertEqual(self.other.get("/api/tasks").json["tasks"],[])

    def test_attempt_resume_and_close(self):
        tid=self.create()
        s=self.act(self.start(tid),"pause")
        self.assertEqual(self.stats()["members"][0]["state"],"paused")
        self.assertEqual(self.staff.get("/api/tasks/pending").json["count"],1)
        self.assertEqual(self.other.get("/api/tasks/pending").json["count"],0)
        self.assertEqual(self.staff.post("/sessions",json=dict(taskId=tid),headers=HEAD).status_code,409)
        self.admin.post("/api/tasks/"+tid+"/close",headers=HEAD)
        self.act(self.act(s,"send"),"grade")
        self.assertEqual(self.stats()["done"],1)
        self.assertEqual(self.staff.post("/sessions",json=dict(taskId=tid),headers=HEAD).status_code,409)

    def test_retry_and_delete(self):
        tid=self.create(employees=None)
        self.act(self.start(tid),"abandon")
        self.act(self.start(tid),"delete")
        self.assertIsNone(self.stats()["average"])
        for score in [50,80,40]:
            s=self.act(self.start(tid),"send")
            parts=[10,20,10,0,0,0] if score==40 else [10,20,10,10,0,0] if score==50 else [15,30,15,10,5,5]
            with patch("training.generate", return_value=dict(rows=[dict(score=x) for x in parts])):
                done=self.act(s,"grade")
            self.act(done,"delete")
        t=self.stats()
        self.assertEqual((t["average"],t["completion"],t["passRate"],t["passed"]),(80,50,100,1))
        self.assertEqual(t["axes"]["事实核查"],100)
        self.assertNotIn("请问取现用途",str(t))
        self.assertNotIn("report",t["members"][0])
        m=self.staff.get("/api/tasks").json["tasks"][0]["members"][0]
        self.assertEqual([a["score"] for a in m["attempts"]],[50,80,40])
        self.assertIsNone(m["report"])
        self.assertEqual([sum(a["parts"]) for a in m["attempts"]],[50,80,40])
        self.assertEqual(m["parts"],m["attempts"][1]["parts"])
        self.assertEqual([d["cap"] for d in t["dimensions"]],[15,30,20,10,15,10])

    def test_individual_dimensions_are_scoped(self):
        tid=self.create(employees=None)
        for user,parts in [(self.staff,[15,25,20,10,15,5]),(self.other,[10,20,15,10,15,10])]:
            with patch.object(self,"staff",user):
                session = self.act(self.start(tid),"send")
                with patch("training.generate",return_value=dict(
                    rows=[dict(score=x) for x in parts])):
                    self.act(session,"grade")
        t=self.stats()
        self.assertEqual(t["axes"]["确认行动"],75)
        self.assertEqual([m["attempts"][0]["parts"][-1] for m in t["members"]],[5,10])
        mine=self.staff.get("/api/tasks").json["tasks"][0]
        self.assertEqual(len(mine["members"]),1)
        self.assertEqual(mine["axes"]["确认行动"],50)
        self.assertEqual(mine["members"][0]["parts"],[15,25,20,10,15,5])

    def test_late_csv(self):
        tid=self.create(title="=1+2")
        with patch("assignments.now",return_value=self.plan["deadline"]+1):
            self.assertEqual(self.stats()["members"][0]["status"],"已逾期")
            self.act(self.act(self.start(tid),"send"),"grade")
        self.assertTrue(self.stats()["members"][0]["late"])
        self.assertEqual(self.staff.get("/api/tasks/pending").json["count"],0)
        data=self.admin.get("/api/tasks/"+tid+"/export").data.decode("utf-8-sig")
        header,line=list(csv.reader(io.StringIO(data)))
        self.assertEqual(len(header),len(line))
        self.assertEqual((line[0],line[7]),("'=1+2","是"))

    def test_free_practice(self):
        self.create()
        s=self.staff.post("/sessions",json=dict(i=0,persona="平和",ai=False),headers=HEAD).json
        self.act(self.act(s,"send"),"grade")
        self.assertEqual(self.stats()["done"],0)

    def test_published(self):
        published.PublishedTests.setUp(self)
        event=published.PublishedTests.publish(self)["event"]
        key=f"case/{self.cid}/2"
        tid=self.create(scene=key)
        s=self.start(tid)
        self.assertEqual(s["sceneVersion"],2)
        self.assertNotIn("role",s)
        self.admin.post(self.url+"/withdraw",json=dict(version=2,event=event),headers=HEAD)
        self.assertFalse(self.stats()["available"])
        self.act(s,"abandon")
        self.assertEqual(self.staff.post("/sessions",json=dict(taskId=tid),headers=HEAD).status_code,409)
