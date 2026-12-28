import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import app
import auth

API = "/api/admin/cases"
HEAD = {"Origin":"http://localhost"}
ITEM = dict(title="两次柜面业务", text="1 月 9 日开户。1 月 12 日入账 5 万元，客户到柜面取现。")


class DraftTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(app.app.config, TRAINING_DB=Path(folder)/"db.sqlite3"))
        self.admin = app.app.test_client()
        self.staff = app.app.test_client()
        with app.app.app_context(), auth.database() as db:
            for web,role in [(self.admin,"admin"), (self.staff,"employee")]:
                db.execute("INSERT INTO users VALUES(?,?,?,?)",(role,role,"unused",role))
                db.execute("INSERT INTO logins VALUES(?,?,?)",(auth.digest(role),role,10**10))
                web.set_cookie(auth.COOKIE,role)

    def create(self):
        r = self.admin.post(API,json=ITEM,headers=HEAD)
        self.assertEqual(r.status_code,201)
        return API+"/"+r.json["id"]

    def test_roles(self):
        url = self.create()
        self.assertEqual(app.app.test_client().get(API).status_code,401)
        for path in (API,url,"/admin/cases"):
            self.assertEqual(self.staff.get(path).status_code,403)
        for method,path in [("post",API),("patch",url),("post",url+"/archive"),("post",url+"/restore")]:
            self.assertEqual(getattr(self.staff,method)(path,json={"version":1},headers=HEAD).status_code,403)
        self.assertEqual(self.admin.patch(url,json={"version":1}).status_code,403)

    def test_scenes(self):
        catalog = self.staff.get("/case-templates").json
        url=self.create()
        scenes=[dict(title="开户",clues="村分红"),dict(title="取现",statement="收到5万元",missing="取现金额")]
        self.assertEqual(self.admin.patch(url,json=dict(version=1,scenes=scenes),headers=HEAD).status_code,422)
        r=self.admin.patch(url,json=dict(version=1,scenes=scenes[1:]),headers=HEAD)
        self.assertEqual(r.status_code,200)
        second, = self.admin.get(url).json["scenes"]
        self.assertTrue(second["id"])
        self.assertEqual(second["missing"],"取现金额")
        self.assertEqual(r.json["text"],ITEM["text"])
        self.assertEqual(self.admin.get(API).json[0]["count"],1)
        self.assertEqual(self.staff.get("/case-templates").json,catalog)

    def test_stale(self):
        url=self.create()
        for title,status in [("new",200),("stale",409)]:
            self.assertEqual(self.admin.patch(url,json=dict(version=1,title=title),headers=HEAD).status_code,status)
        self.assertEqual(self.admin.get(url).json["title"],"new")

    def test_archive(self):
        url=self.create()
        self.assertEqual(self.admin.post(url+"/archive",json=dict(version=1),headers=HEAD).json["status"],"archived")
        self.assertEqual(self.admin.patch(url,json=dict(version=2,title="X"),headers=HEAD).status_code,409)
        r=self.admin.post(url+"/restore",json=dict(version=2),headers=HEAD)
        self.assertEqual((r.json["status"],r.json["version"],r.json["text"]),("draft",3,ITEM["text"]))

    def test_input(self):
        for data in [dict(title=" "),dict(title="空案"),dict(**ITEM,status="published"),
                     dict(**ITEM,scenes=[{"title":"a","id":"f"*32}]),dict(**ITEM,scenes=[{}])]:
            self.assertEqual(self.admin.post(API,json=data,headers=HEAD).status_code,422)
        self.assertEqual(self.admin.get(API).json,[])

    def test_example_roles_and_timeline(self):
        endpoint = "/api/admin/examples/gong"
        self.assertEqual(self.staff.post(endpoint,headers=HEAD).status_code,403)
        self.assertEqual(self.admin.post(endpoint).status_code,403)
        result = self.admin.post(endpoint,headers=HEAD)
        self.assertEqual(result.status_code,201)
        row = result.json["item"]
        self.assertIn("17:32",row["text"])
        self.assertIn("好友添加时间",row["analysis"])
        second, = row["scenes"]
        self.assertIn("日常结息",second["background"])
        self.assertNotIn("冻结",str(row["scenes"]))
        self.assertIn("30000",second["statement"])
        self.assertNotIn("表弟",second["brief"])

    def test_example_preserves_edits(self):
        endpoint = "/api/admin/examples/gong"
        row = self.admin.post(endpoint,headers=HEAD).json["item"]
        self.admin.patch(API+"/"+row["id"],json=dict(version=1,analysis="校对"),headers=HEAD)
        again = self.admin.post(endpoint,headers=HEAD)
        self.assertEqual(again.status_code,200)
        self.assertEqual(again.json["item"]["analysis"],"校对")
        self.assertEqual(len(self.admin.get(API).json),1)

    def test_analysis_optional(self):
        url=self.create()
        self.assertEqual(self.admin.get(url).json["analysis"],"")
        self.admin.patch(url,json=dict(version=1,analysis="核实"),headers=HEAD)
        self.assertEqual(self.admin.get(url).json["analysis"],"核实")

    def test_single_scene_creation(self):
        self.assertEqual(len(self.admin.get(self.create()).json["scenes"]),1)
        bad=dict(**ITEM,scenes=[dict(title="A"),dict(title="B")])
        self.assertEqual(self.admin.post(API,json=bad,headers=HEAD).status_code,422)

    def test_previous_revisions(self):
        import json
        url=self.create()
        cid=url.split("/")[-1]
        scenes=[dict(title="开户",id="a"*32),dict(title="取现",id="b"*32,clues="手工修改")]
        payload=json.dumps(dict(**ITEM,scenes=scenes,analysis="我的分析"))
        with app.app.app_context(),auth.database() as db:
            db.execute("UPDATE case_revisions SET payload=? WHERE case_id=?",(payload,cid))
        self.assertEqual(len(self.admin.get(url).json["scenes"]),2)
        for version,action in enumerate(["archive","restore"],1):
            self.assertEqual(self.admin.post(url+"/"+action,json=dict(version=version),headers=HEAD).json["scenes"],scenes)
        result=self.admin.patch(url,json=dict(version=3,scenes=scenes[1:]),headers=HEAD).json
        self.assertEqual(result["analysis"],"我的分析")
        self.assertEqual(result["scenes"][0]["clues"],"手工修改")
        with app.app.app_context(),auth.database() as db:
            self.assertEqual(db.execute("SELECT payload FROM case_revisions WHERE version=1 AND case_id=?",(cid,)).fetchone()[0],payload)
