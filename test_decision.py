"""Exercise the structured review boundary with fixed model outputs, not a live API."""
import json
import unittest

from agents import generate
from app import cases
from test_case_generation import fake_client
from test_regular import DIALOGUE


class DecisionTests(unittest.TestCase):
    def grade(self, history, decision, i=None, facts=(), flow_from=None):
        case = cases[i] if i is not None else {"简报": "客户申请办理业务", "流水": "个人转入5万元" if flow_from else ""}
        # Raw hits (including the old codes) cannot substitute for checked evidence.
        hits = [dict(code=k, turn=1, note=k) for k in ("pause","proceed","decision",*facts)]
        answer = dict(hits=hits, decision=decision, coaching=["点评"]*(len(history)//2),
                      summary="", good="", issue="", rewrite="")
        calls = []
        with fake_client(answer,calls) as client:
            report = generate(client,"mock",i,case,history,True,bool(flow_from),
                              "success","平和",[],flow_from=flow_from)
        self.assertEqual(len(calls),1)
        data = json.loads(calls[0]["messages"][1]["content"])
        self.assertNotIn("结局",data)
        self.assertNotEqual(data["类型"],"风险")
        self.assertEqual(set(data["行为表"]) & {"decision","pause","proceed"},{"decision"})
        self.action = next(a for a in report["actions"] if a["code"]=="decision")
        return report["rows"][3]["score"]

    def test_split_disposition(self):
        h = ["我想开卡收稿费。","还有其他用途吗？","以前的一个同事说过，想借我的卡收一笔货款。",
             "建议您明确拒绝前同事的借卡和代收款请求。插画收款需求按正常流程核实办理。",
             "我会拒绝代收。","以后怎么使用？","自己收稿费。"]
        d = dict(kind="分别处理", turn=2, source="客户", source_quote="想借我的卡收一笔货款",
                 employee_quote="明确拒绝前同事的借卡和代收款请求", note="拒绝代收，保留正常开户")
        self.assertEqual(self.grade(h,d),10)
        self.assertEqual(self.action["turn"],2)
        self.assertIn("分别处理", self.action["note"])
        for change in [dict(turn=1), dict(source_quote="自己收稿费"),dict(employee_quote="暂停全部业务"),
                       dict(source="流水",source_quote="个人转入5万元")]:
            self.assertEqual(self.grade(h,dict(d,**change),flow_from=3),0)
            self.assertTrue(self.action["unverified"])

    def test_other_contexts(self):
        for kind,source,staff in [
            ("正常办理","合同和账户都核对过了","资料核对一致，可以继续办理。"),
            ("制止风险","对方让我共享屏幕","请立即结束屏幕共享。"),
            ("进一步核实","对方临时换了账号","请先拨打合同上的电话核实，确认后再付。"),
            ("紧急止损","钱已经转过去了","请马上联系银行申请止付并报警。")]:
            d = dict(kind=kind,turn=1,source="客户",source_quote=source,employee_quote=staff,note=kind)
            self.assertEqual(self.grade([source,staff,"好的"],d),10)

    def test_no_decision_even_with_keywords_or_customer_initiative(self):
        for text in ["不用核实，一律暂停办理。","您准备暂停吗？","直接正常办理就行。"]:
            self.assertEqual(self.grade(["我要汇款。",text,"我先不汇款。"],None),0)

    def test_contract_checks_still_required(self):
        d = dict(kind="正常办理",turn=5,source="客户",source_quote="装修尾款",
                 employee_quote="确认一致后就可以按正常流程办理转账",note="核实后办理")
        self.assertEqual(self.grade(DIALOGUE,d,6),0)
        self.assertEqual(self.grade(DIALOGUE,d,6,("fact0","fact1","fact2")),10)
