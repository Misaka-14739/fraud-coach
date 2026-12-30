"""Replay a published exercise through the normal grading path without a live model."""
import json
import unittest
from unittest.mock import patch

import training
from rubric import rules
from test_case_generation import fake_client


class ReviewTests(unittest.TestCase):
    def grade(self, *, follow=False, reply="我先不取钱，去市场监管部门核实。", quote=None,
              statement="", flow=False, compare=True, confirm=True):
        history = ["取五万元。", "买什么？", "买保健品，还没查过价格。",
                   "没查价格就要花五万元，是什么原因？", "看了介绍就想买。",
                   "建议暂缓取现，去市场监管部门核实。您看可以吗？", reply]
        s = dict(i=None, snapshot=[""]*5+history[:1], role={"流水":statement}, goals="核实商品",
                 h=history, ai=True, persona="平和", flow=flow, status="active", trace=[], outcome=None)
        decision = dict(state="success", label="成功劝阻")
        training.settle_turn(s, decision, history[-2])
        if reply == "好的。":
            self.assertNotIn("provisional", s)
        else:
            self.assertEqual((s["status"], s["provisional"]), ("active", "success"))
        hits = [dict(code="fact0", turn=1, note="询问用途")]
        comparison = dict(turn=2, employee_quote="没查价格就要花五万元",
                          source="客户", source_quote="还没查过价格", note="对照未核价与购买金额追问")
        if confirm:
            hits.append(dict(code="confirm", turn=3, note="征询意愿"))
        comments = ["询问用途", "追问金额", "客户同意核实"]
        if follow:
            history.extend(["请保留通话记录。您接下来准备怎么做？", "先不取钱，保留记录，去核实。"])
            training.settle_turn(s, decision, history[-2])
            self.assertEqual(s["status"], "pending")
            hits.extend([dict(code="plan", turn=4, note="确认行动"), dict(code="support", turn=4, note="留存记录")])
            comments.append("客户已说明计划，无需再次要求复述。")
        answer = dict(hits=hits, compare=comparison if compare else None, summary="暂缓", good="核实", issue="说明原因", rewrite="请问用途",
                      proofs=[dict(code="plan", turn=4, employee_quote="您接下来准备怎么做",
                                   customer_quote="先不取钱，保留记录，去核实", note="确认后续安排")] if follow else [],
                      coaching=comments, agreement=dict(turn=3, proposal="去市场监管部门核实",
                      commitment=reply if quote is None else quote))
        calls = []
        with fake_client(answer,calls) as client, patch("training.save", side_effect=lambda x:x):
            result = training.advance(s, {"action":"grade"}, [], client, "mock")
        self.assertEqual(result["status"], "done")
        self.assertEqual(result["r"]["outcome"], "手动结束" if reply == "好的。" else "成功劝阻")
        self.assertEqual(len(calls),1)
        self.data = json.loads(calls[0]["messages"][1]["content"])
        return result["r"]

    def test_direct(self):
        report = self.grade()
        self.assertEqual(report["rows"][5]["score"],10)
        self.assertEqual(report["rows"][1]["score"],15)
        self.assertIn("交叉核实",self.data["行为表"]["compare"])
        self.assertIn("未提供",self.data["流水"])
        self.assertNotIn("查询账户流水",[a["label"] for a in report["actions"]])

    def test_followup(self):
        report = self.grade(follow=True)
        self.assertEqual(report["rows"][5]["turns"],[3,4])
        self.assertEqual(report["rows"][4]["score"],5)
        self.assertNotIn("无需再次要求复述",str(report))
        self.assertEqual(report["coaching"][1],"追问金额")

    def test_no_unearned_points(self):
        for opts in [dict(quote="我会打给家人"),dict(quote=""),dict(reply="好的。")]:
            self.assertEqual(self.grade(**opts)["rows"][5]["score"],5)
        self.assertEqual(self.grade(confirm=False)["rows"][5]["score"],0)
        self.assertEqual(self.grade(compare=False)["rows"][1]["score"],5)

    def test_statement(self):
        for read in (True,False):
            report=self.grade(statement="模拟流水",flow=read,compare=False)
            self.assertEqual(report["rows"][1]["score"],10 if read else 5)
            self.assertEqual(self.data["流水"],"模拟流水" if read else "已提供，未查询")
            self.assertIn("凭证",self.data["行为表"]["compare"])
            self.assertEqual(sum(p for _,dim,p,_ in rules(None,read) if dim==1),30)


class EvidenceTests(unittest.TestCase):
    history = ["您好，我想取点现金。", "请问取款用途？", "我取三万元付二手车款，卖方要求付现金。",
               "收到5万元的个人转账，取出的3万元是从这笔钱里支出的吗？", "朋友借给我五万，先取三万。",
               "为什么只取三万？", "剩下的一万五千元转账付。",
               "您之前说要付现金，现在又说要转账，是商量好的吗？", "对，分两次付。",
               "车主身份核实了吗？", "我没核对身份证。",
               "我理解您想尽快买到心仪车辆的心情。未核实车主身份就付款可能无法过户。先暂停付款，去车管所核实，您看可以吗？",
               "我先不付款，去车管所核实。"]
    compare = dict(turn=2, employee_quote="取出的3万元是从这笔钱里支出的吗",
                   source="流水", source_quote="收到个人转入5万元", note="核对入账与取现的关系")
    empathy = dict(turn=6, employee_quote="我理解您想尽快买到心仪车辆的心情",
                   source="客户", source_quote="付二手车款", note="主动理解购车需求")

    def replay(self, comparison, first=2, read=True, empathy=None):
        s = dict(i=None, snapshot=["取现", "取现", "高级", "蔡某", "请独立核查取现业务。", self.history[0]],
                 role={"流水":"1月12日收到个人转入5万元。", "已审核设定":"内部人物设定",
                       "线索":"隐藏线索", "背景":"登记代发工资", "简报":"原始中级简报",
                       "客户资料":{"职业":{"内容":"隐藏职业","柜面已知":False}}},
                 goals="询问开户用途", h=self.history.copy(), ai=True, persona="平和", flow=read,
                 status="active", trace=[], provisional="success", outcome=None)
        if first:
            s["flowFrom"] = first
        hits = [dict(code=k,turn=n,note=k) for n,group in enumerate(
            ["respect why fact0","fact2","fact1","","fact3","confirm pause verify support explain harm"],1)
            for k in group.split()]
        # Unverified hits must never bypass the dedicated source checks.
        hits += [dict(code=k,turn=2,note="不可信") for k in ("compare","empathy")]
        answer = dict(hits=hits, compare=comparison, empathy=empathy, coaching=["点评"]*6,
                      proofs=[dict(code=k,turn=6,employee_quote=q,customer_quote=None,note=k) for k,q in
                              [("verify","去车管所核实"),("explain","未核实车主身份就付款"),("harm","可能无法过户")]],
                      decision=dict(turn=6,kind="制止风险",employee_quote="先暂停付款",
                                    source="客户",source_quote="我没核对身份证",note="未确认身份先停付"),
                      summary="暂缓", good="核实", issue="继续跟进", rewrite="请留存记录",
                      agreement=dict(turn=6,proposal="去车管所核实",commitment="去车管所核实"))
        calls=[]
        with fake_client(answer,calls) as client, patch("training.save",side_effect=lambda x:x):
            session=training.advance(s,{"action":"grade"},[],client,"mock")
        self.assertEqual(len(calls),1)
        data=json.loads(calls[0]["messages"][1]["content"])
        self.assertEqual(data["简报"],s["snapshot"][4])
        for secret in ("原始中级简报","隐藏职业","内部人物设定","隐藏线索","登记代发工资"):
            self.assertNotIn(secret,str(data))
        if not read:
            self.assertNotIn("收到个人转入5万元",str(data))
        report=session["r"]
        self.actions={a["code"]:a for a in report["actions"]}
        return [row["score"] for row in report["rows"]]

    def test_direct_close_and_contextual_empathy(self):
        self.assertEqual(self.replay(self.compare,empathy=self.empathy), [15,30,20,10,15,10])
        self.assertIn("流水「收到个人转入5万元」",self.actions["compare"]["note"])
        self.assertEqual(self.actions["empathy"]["turn"],6)

    def test_customer_comparison_without_read(self):
        pair=dict(turn=4,employee_quote="之前说要付现金，现在又说要转账",
                  source="客户",source_quote="剩下的一万五千元转账付",note="核实付款安排")
        self.assertEqual(self.replay(pair,read=False)[:2],[10,25])
        self.assertFalse(self.actions["flow"]["system"])

    def test_invalid_sources(self):
        for change in [dict(source="简报",source_quote="登记代发工资"),
                       dict(source="客户",source_quote="我没核对身份证"),
                       dict(source="客户",source_quote="朋友借给我五万"),
                       dict(employee_quote="对照银行登记"), dict(turn=0), dict(turn=20)]:
            self.assertEqual(self.replay(dict(self.compare,**change))[1],25)
        self.assertEqual(self.replay(self.compare,empathy=dict(self.empathy,source_quote="客户很着急"))[0],10)

    def test_flow_timing(self):
        self.assertEqual(self.replay(self.compare,first=3)[1],25)
        self.assertTrue(self.actions["compare"]["unverified"])
        self.assertEqual(self.replay(self.compare,read=False)[1],20)
        self.assertEqual(self.replay(self.compare,first=None)[1],30)

    def test_repeat_lookup_preserves_first_turn(self):
        s=dict(i=0, snapshot=[""]*5+self.history[:1], h=self.history[:3], ai=False, flow=False,status="active")
        with patch("training.save",side_effect=lambda x:x):
            training.advance(s,{"action":"flow"},[],None,None)
            s["h"].extend(self.history[3:5])
            training.advance(s,{"action":"flow"},[],None,None)
        self.assertEqual(s["flowFrom"],2)

    def test_original_punctuation_preserved(self):
        from agents import quoted_span
        self.assertEqual(quoted_span("上午 06：59 收到", "上午06:59"), "上午 06：59")
        self.assertIsNone(quoted_span("总价4.5万元", "45万元"))

    def test_offline_courtesy_alone(self):
        from rubric import detect
        history = ["取钱。","感谢您的理解，开户用途是什么？","日常消费。"]
        hits = detect(0, [], history, [{},{"fact":None}]).hits
        self.assertFalse({"empathy","compare"} & {h.code for h in hits})
