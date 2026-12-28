import unittest

import app
import auth
import test_case_admin as drafts


class PublicationTests(unittest.TestCase):
    setUp = drafts.DraftTests.setUp

    def import_case(self):
        item = self.admin.post("/api/admin/examples/gong", headers=drafts.HEAD).json["item"]
        self.url = drafts.API + "/" + item["id"]
        return item

    def change(self, action, version, event, code=200):
        r = self.admin.post(self.url+"/"+action, json=dict(version=version,event=event), headers=drafts.HEAD)
        self.assertEqual(r.status_code, code, r.json)
        return r.json

    def test_revisions(self):
        self.import_case()
        live = self.change("publish",1,0)
        self.assertEqual(live["live"],1)
        r = self.admin.patch(self.url,json=dict(version=1,title="新版"),headers=drafts.HEAD)
        self.assertEqual(r.json["live"],1)
        self.assertEqual(self.admin.get(drafts.API).json[0]["live"],1)
        self.change("publish",1,live["event"],409)
        new = self.change("publish",2,live["event"])
        self.assertEqual(new["live"],2)
        self.assertEqual(self.admin.post(self.url+"/archive",json=dict(version=2),headers=drafts.HEAD).status_code,409)
        self.assertIsNone(self.change("withdraw",2,new["event"])["live"])
        with app.app.app_context(),auth.database() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM case_revisions").fetchone()[0],2)
            self.assertEqual([tuple(r) for r in db.execute("SELECT action,version FROM case_publications ORDER BY event")],
                             [("publish",1),("publish",2),("withdraw",2)])

    def test_stale_tabs(self):
        self.import_case()
        a = self.change("publish",1,0)
        self.change("publish",1,a["event"],409)
        b = self.change("withdraw",1,a["event"])
        self.change("publish",1,b["event"])
        self.change("withdraw",1,a["event"],409)
        self.assertEqual(self.admin.get(self.url).json["live"],1)

    def test_validation(self):
        self.url = drafts.DraftTests.create(self)
        self.change("publish",1,0,422)
        self.import_case()
        a = self.change("publish",1,0)
        self.admin.patch(self.url,json=dict(version=1,fiction="演练设定"),headers=drafts.HEAD)
        self.change("publish",2,a["event"],409)
        self.assertEqual(self.admin.get(self.url).json["live"],1)
        self.admin.post(self.url+"/approve",json=dict(version=2),headers=drafts.HEAD)
        self.assertEqual(self.change("publish",3,a["event"])["live"],3)

    def test_access(self):
        self.import_case()
        for action in ["publish","withdraw"]:
            url = self.url+"/"+action
            data = dict(version=1,event=0)
            self.assertEqual(self.staff.post(url,json=data,headers=drafts.HEAD).status_code,403)
            self.assertEqual(self.admin.post(url,json=data).status_code,403)
        self.admin.post(self.url+"/archive",json=dict(version=1),headers=drafts.HEAD)
        self.change("publish",2,0,409)

    def test_employee_catalog_projection(self):
        path = "/api/published-scenes"
        self.assertEqual(app.app.test_client().get(path).status_code,401)
        self.assertEqual(self.staff.get(path).json,[])
        item = self.import_case()
        self.assertEqual(self.staff.get(path).json,[])
        self.change("publish",1,0)
        scene = item["scenes"][0]
        expected = dict(id=item["id"],version=1,title=scene["title"],
                        business=scene["business"],brief=scene["brief"])
        for user in (self.admin,self.staff):
            r = user.get(path)
            self.assertEqual(r.json,[expected])
            self.assertIn("no-store",r.headers["Cache-Control"])

    def test_catalog_snapshot_and_withdrawal(self):
        path = "/api/published-scenes"
        scene = self.import_case()["scenes"][0]
        first = self.change("publish",1,0)
        self.admin.patch(self.url,json=dict(version=1,scenes=[dict(scene,title="新场景")]),headers=drafts.HEAD)
        self.assertEqual(self.staff.get(path).json[0]["title"],scene["title"])
        updated = self.change("publish",2,first["event"])
        self.assertEqual([r["title"] for r in self.staff.get(path).json],["新场景"])
        closed = self.change("withdraw",2,updated["event"])
        self.assertEqual(self.staff.get(path).json,[])
        self.change("publish",2,closed["event"])
        self.assertEqual(len(self.staff.get(path).json),1)
