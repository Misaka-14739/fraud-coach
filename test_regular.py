"""Regression tests for the normal renovation payment scenario."""
import unittest
from agents import OUTCOMES
from app import cases
from rubric import Evaluation, Hit, score, regular_hits, detect

DIALOGUE = [
    cases[6][5],
    "郑女士您好，我理解您和对方约好了今天结清款项，我会尽快协助您办理。为了保障您的资金安全，我们需要简单核实一下转账情况。方便问一下，这笔26000元的尾款具体是什么项目的款项呢？",
    "家里装修验收完了，这两万六是装修尾款。",
    "明白了，郑女士。为了避免款项误转，方便确认一下，您这笔装修尾款是转给装修公司的对公账户，还是个人账户呢？收款方的名称和账号与您签订的装修合同中约定的一致吗？",
    "是转给装修公司的对公账户，收款方名称和账号都跟合同上一致。",
    "好的，郑女士。您刚才提到装修已经验收完成，请问您手边有装修合同、工程验收单或者尾款结算单吗？这笔26000元的尾款金额和付款时间是否与合同约定一致？如果方便的话，我们可以一起核对一下相关内容，其他无关的个人隐私无需展示。",
    "合同和验收单我都带了，金额和账户咱们可以一起核对一下。付款时间我得看看合同才清楚。",
    "好的，郑女士，我们可以一起核对合同中的尾款金额、付款时间和收款账户。另外，为了防止有人冒充装修公司临时更换收款账户，请问您是否通过合同上预留的联系电话，或者之前一直联系的装修公司负责人，独立核实过这次付款安排？近期有没有人通知您更换收款账户？",
    "我当面跟项目经理确认过，也打了合同原件上的公司电话。",
    "郑女士，您通过当面确认和拨打合同原件上的公司电话进行核实，做得很谨慎。目前您提供的信息与正常装修尾款支付的情况相符。我们再一起核对一下合同约定的付款时间、26000元的尾款金额以及收款账户，确认一致后就可以按正常流程办理转账。建议您保留好合同、验收单和转账凭证，方便日后查验。您看这样安排可以吗？确认无误后，您是否愿意继续办理这笔转账？",
    "可以，咱们先核对合同里的付款时间、金额和账户，确认一致后就按正常流程转账。",
]


def replay(history):
    # Reuse the other rubric hits visible in the report, without a live SDK call.
    groups = ["empathy fact0", "why fact1", "respect fact2", "fact3 harm verify",
              "explain proceed support confirm"]
    hits = [Hit(code=c, turn=t, note=c) for t, group in enumerate(groups, 1)
            for c in group.split()]
    assessment = Evaluation(hits=hits, summary="", good="", issue="", rewrite="")
    return score(6, history, False, "verified", OUTCOMES["verified"], assessment)


class RegularTests(unittest.TestCase):
    def test_replay(self):
        report = replay(DIALOGUE)
        self.assertEqual([r["score"] for r in report["rows"]], [15,25,20,10,15,10])
        self.assertIn("付款时间", report["issue"])

    def test_completed(self):
        h = DIALOGUE.copy()
        h[6] = "我核对过，金额和付款时间跟合同都一致。"
        self.assertEqual(replay(h)["rows"][1]["score"], 30)

    def test_separate_checks(self):
        h = ["", "请核对合同尾款金额。", "金额一致。",
             "请核对合同付款时间。", "付款时间也一致。"]
        self.assertEqual([x.turn for x in regular_hits(h) if x.code == "payment"], [2])

    def test_proposal(self):
        for answer in ["好的。", "付款时间和金额还没确认是否一致。", "金额一致，付款时间得看一下。"]:
            hits = list(regular_hits(["", DIALOGUE[5], answer]))
            self.assertEqual([h.code for h in hits], ["check"])

    def test_no_plan(self):
        for answer in ["好的。", "先核对付款时间。", "核对后再决定要不要转账。", "我再想想，核实后再转账。", "核对后可以转账吗？", "账户不一致，先不转账。"]:
            self.assertNotIn("plan", {h.code for h in regular_hits(["", DIALOGUE[-2], answer])})

    def test_offline(self):
        h = DIALOGUE + DIALOGUE[-2:]
        a = detect(6, cases[6], h, [dict(fact=k) for k in [None,0,1,2,3,None,None]])
        report = score(6, h, False, "verified", OUTCOMES["verified"], a)
        self.assertEqual(report["rows"][1]["score"], 25)
        self.assertEqual(report["rows"][5]["score"], 10)

    def test_high_risk(self):
        h = ["", "您愿意继续办理吗？", DIALOGUE[-1]]
        report = score(5, h, False, "manual", OUTCOMES["manual"], detect(5, cases[5], h))
        self.assertEqual(report["rows"][5]["score"], 5)
