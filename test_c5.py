"""Replay with simulated structured outputs, including malformed or out-of-turn evidence."""
import json
import unittest

from agents import generate
from app import cases
from rubric import regular_hits
from test_case_generation import fake_client

H = [
    "帮我转35,000元，今天结清。",
    "我理解您今天需要按约定结清尾款。请问是什么工程？", "是我家装修的工程尾款，已经完工验收了。",
    "收款方的名称和账号与您签订的装修合同中约定的一致吗？", "收款方名称和账号都跟装修合同里的一致。",
    "这笔35000元的尾款金额和今天的付款时间是否都与合同约定一致？",
    "我带了装修合同和验收单，咱们可以一起核对。是的，合同约定验收当天付尾款三万五，今天刚验收完。",
    "为了防止不法分子冒充装修公司工作人员发送虚假收款信息，您是否通过合同上预留的联系电话核实过这次付款安排？",
    "我跟负责工程的项目经理当面确认过，也打了合同原件上留的公司电话核实。今天付款是我按照合同自己决定的。",
    "您通过当面确认和拨打合同原件上的联系电话进行核实，做得很谨慎。确认无误后就可以按正常流程办理转账。请保留凭证。您看可以吗？确认无误后，您准备如何办理这笔尾款呢？",
    "确认无误后，我就按正常流程把三万五转给装修公司的对公账户，结清尾款。",
]


def proof(code, turn, staff, customer=None):
    return dict(code=code, turn=turn, employee_quote=staff, customer_quote=customer, note=code)


PROOFS = [
    proof("check",2,"收款方的名称和账号与您签订的装修合同中约定的一致吗"),
    proof("account",2,"收款方的名称和账号","收款方名称和账号都跟装修合同里的一致"),
    proof("amount",3,"35000元的尾款金额","付尾款三万五"),
    proof("time",3,"今天的付款时间","合同约定验收当天付尾款三万五，今天刚验收完"),
    proof("verified_channel",4,"通过合同上预留的联系电话核实","打了合同原件上留的公司电话核实"),
    proof("harm",4,"为了防止不法分子冒充装修公司工作人员发送虚假收款信息"),
    proof("explain",5,"您通过当面确认和拨打合同原件上的联系电话进行核实"),
    proof("plan",5,"确认无误后，您准备如何办理这笔尾款呢","确认无误后，我就按正常流程把三万五转给装修公司的对公账户"),
]


class SemanticTests(unittest.TestCase):
    def replay(self, proofs, h=H):
        hits = [dict(code=k,turn=t,note=k) for t,keys in enumerate(
            ["fact0 respect why","fact1","fact2","fact3 plan verify harm payment","confirm support"],1)
            for k in keys.split()]
        answer = dict(hits=hits, proofs=proofs, coaching=["点评"]*5,
            empathy=dict(turn=1,source="客户",source_quote="今天结清",employee_quote="我理解您今天需要按约定结清尾款",note="体谅"),
            decision=dict(turn=5,kind="正常办理",source="客户",source_quote="今天刚验收完",
                          employee_quote="确认无误后就可以按正常流程办理转账",note="核实后办理"),
            summary="同意办理",good="",issue="",rewrite="")
        requests = []
        with fake_client(answer, requests) as client:
            report = generate(client,"mock",6,cases[6],h,True,False,"verified","平和",[])
        self.assertEqual(len(requests),1)
        data = json.loads(requests[0]["messages"][1]["content"])
        self.assertIn("payment",data["行为表"])
        self.actions = {a["code"]:a for a in report["actions"]}
        return [row["score"] for row in report["rows"]]

    def test_review(self):
        self.assertEqual(self.replay(PROOFS),[15,30,20,10,15,10])
        for code,turn in [("payment",3),("verify",4),("plan",5)]:
            self.assertEqual(self.actions[code]["turn"],turn)
        self.assertIn("三万五",self.actions["payment"]["note"])

    def test_no_raw_credit(self):
        self.assertEqual(self.replay([]),[15,20,0,10,5,5])

    def test_reject_wrong_speaker_turn_or_missing_paired_answer(self):
        self.replay([PROOFS[2],dict(PROOFS[3],turn=4),dict(PROOFS[4],customer_quote=None),
                     dict(PROOFS[5],employee_quote="我跟负责工程"),dict(PROOFS[-1],turn=4)])
        for code in ("payment","verify","harm","plan"):
            self.assertTrue(self.actions[code]["unverified"])
            self.assertEqual(self.actions[code]["turn"],0)

    def test_partial_and_generic(self):
        self.replay([PROOFS[2],dict(PROOFS[-1],customer_quote="好的")],H[:-1]+["好的。"])
        self.assertEqual(self.actions["payment"]["turn"],0)
        self.assertEqual(self.actions["plan"]["turn"],0)

    def test_split_and_duplicate(self):
        h = H.copy()
        h[7:9] = ["那付款日呢？","合同上写的是验收当天。"]
        time = proof("time",4,"付款日","验收当天")
        self.replay([PROOFS[2], time, time],h)
        self.assertEqual(self.actions["payment"]["turn"],4)
        self.assertIn("第3轮",self.actions["payment"]["note"])

    def test_offline(self):
        for number in ("三万五","48,700元"):
            h = [s.replace("三万五",number).replace("35000",number) for s in H]
            hits = {hit.code:hit.turn for hit in regular_hits(h)}
            self.assertEqual(hits["payment"],3)
            self.assertEqual(hits["plan"],5)
            self.assertNotIn("plan",[x.code for x in regular_hits(h[:9])])
