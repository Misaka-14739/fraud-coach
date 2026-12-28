import tempfile
import shutil
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import app
import knowledge as kb


class KnowledgeTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("auth.identity", return_value={"id": "fixture", "role": "employee", "name": "test"}))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.local = self.root / 'local'
        self.local.mkdir()
        self.db = self.root / 'test.sqlite3'

    def build_examples(self):
        # Keep the nine built-in examples independent of user imports.
        shutil.copytree(kb.ROOT / "library", self.root / "library")
        self.assertEqual(kb.build(self.root, self.db), 9)

    def test_seven_scenarios(self):
        self.build_examples()
        for query, expected in [('陌生司机 兼职取现','兼职'), ('借卡开户','借卡'),
                                ('自称民警 要转到安全账户','公检法'), ('投资不能提现','投资'),
                                ('退款认证费','快递'), ('孩子催交培训班报名费','亲友'),
                                ('验收装修工程尾款','装修'), ('第三十一条','第三十一条')]:
            with self.subTest(query=query):
                self.assertIn(expected, kb.search(query, self.db)[0]['section'])
        self.assertEqual(len(kb.search('快递退款 800元认证费 屏幕共享',self.db)), 1)
        self.assertEqual(kb.search('天气预报',self.db), [])

    def test_rebuild(self):
        other = self.local/'a.txt'
        other.write_text('新户取现',encoding='utf-8-sig')
        (self.local/'b.md').write_text('# 合同\n装修尾款', encoding='utf8')
        for _ in range(2):
            self.assertEqual(kb.build(self.root,self.db), 2)
        other.unlink()
        self.assertEqual(kb.build(self.root,self.db),1)
        self.assertEqual(kb.search('取现',self.db), [])
        self.assertEqual(kb.search('装修',self.db)[0]['section'],'合同')

    def test_invalid_preserves_index(self):
        self.build_examples()
        (self.local/'empty.txt').touch()
        with self.assertRaises(ValueError):
            kb.build(self.root,self.db)
        self.assertTrue(kb.search('装修',self.db))

    def test_split(self):
        chunks = list(kb.split('演练内容。'*500))
        self.assertTrue(all(len(c)<=480 for c in chunks))
        self.assertEqual(chunks[0][-48:],chunks[1][:48])

    def test_pdf(self):
        import pymupdf
        with pymupdf.open() as pdf:
            pdf.new_page()
            pdf.new_page().insert_text((80,80),'快递理赔核实',fontname='china-s')
            pdf.save(self.local/'柜面.pdf')
        kb.build(self.root,self.db)
        self.assertEqual(kb.search('理赔',self.db)[0]['section'],'第 2 页')

    def test_vectors(self):
        sdk = Mock()
        def result(*vectors):
            return SimpleNamespace(data=[SimpleNamespace(index=i,embedding=v)
                                         for i,v in reversed(list(enumerate(vectors)))])
        sdk.embeddings.create.side_effect = [result([2,0],[0,1]), result([1,0])]
        (self.local/'a.md').write_text('# 甲\n借卡收款\n# 乙\n装修工程',encoding='utf8')
        kb.build(self.root,self.db,sdk)
        self.assertEqual(kb.search('资金过账',self.db,sdk)[0]['section'],'甲')
        self.assertFalse(kb.search('资金过账',self.db))

    def test_api(self):
        web = app.app.test_client()
        def post(q):
            return web.post('/knowledge/search',json={'query':q},headers={'Origin':'http://localhost'})
        with patch.dict(app.app.config, KB_DB=self.db):
            self.assertEqual(post('退款').status_code,400)
            self.build_examples()
            self.assertIn('快递',post('退款 共享').json[0]['section'])
            for q in [None,' ','测'*501]:
                self.assertEqual(post(q).status_code,400)
            self.assertEqual(web.post('/knowledge/search',json={'query':'退款'}).status_code,403)
