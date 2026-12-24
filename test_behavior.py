import unittest
import behavior
from app import cases
from unittest.mock import patch
from agents import generate, Reply


class BehaviorTests(unittest.TestCase):
    def test_customer_evidence(self):
        point = behavior.initial("平和")[0]
        for text in ("借他收款会有什么风险吗？", "我不觉得有风险", "如果有风险就先不借，联系主管核实"):
            behavior.feedback(1, point, text)
            self.assertLessEqual(point["values"][3], 18)
        behavior.feedback(6, point, "我明白冒充的风险，先不转，联系主管核实")
        self.assertLessEqual(point["values"][3], 18)

    def test_courtesy(self):
        point = behavior.initial("平和")[0]
        for _ in range(20):
            point["values"] = behavior.adjusted(point, ["回应顾虑","说明核查原因","核查新线索"])
        self.assertTrue(all(0 < n < 100 for n in point["values"]))

    def test_opening(self):
        trace = behavior.initial("平和")
        h = [cases[1][5]]
        turns = [
            ("许先生您好，我理解您希望今天就能办好银行卡，我会尽快协助您办理。为了保障您的账户安全，方便问一下，您这次开户主要是做什么用途的呢？","我做设计的，办卡主要是想收点项目款。"),
            ("您刚才提到自己从事设计工作，方便介绍一下平时主要承接哪些设计项目吗？您今天带来的这些作品样稿，有对应的客户订单或者合作合同吗？","我刚开始接单，目前还没有签合同。"),
            ("明白了，许先生，刚开始接单还没有正式签订合同也是可以理解的。那您目前预计每个月大概能接到多少笔订单？每笔设计费用大概是多少呢？这样我们也能根据您的实际业务需求，协助您选择合适的手机银行转账额度。","我每个月大概接一两单，每单几百块。"),
            ("好的，许先生，了解您的业务情况了。另外，为了保障您的账户安全，我想再跟您确认一下，除了收取自己的设计费用之外，这张银行卡还有其他用途吗？银行卡和手机银行是否都会由您本人保管和使用？有没有朋友或者合作伙伴请您帮忙代收款项？","有个朋友说想先借我的卡收几天货款，之后就还给我。"),
            ("许先生，感谢您如实告诉我这些情况。您刚才提到开户主要是为了收取自己的设计费用，每个月一两笔，每笔几百元。但朋友借用您的银行卡收取货款，与您原本的开户用途并不一致。方便问一下，您的朋友为什么不能使用自己的银行卡收款呢？您是否了解这些货款的具体来源？","他为什么不用自己的卡、货款具体从哪儿来，我都不太清楚。借他收几天款会有什么风险吗？"),
            ("许先生，我理解您是出于好意想帮助朋友，但即使只借几天，也存在比较大的风险。因为银行卡是以您的身份开立的，而您又不清楚这些资金的来源和用途。如果对方利用您的账户接收诈骗资金或转移非法资金，您的账户可能被冻结，甚至可能需要配合公安机关调查，影响您正常的生活和工作。为了保护您的权益，建议您先不要把银行卡借给朋友，也不要提供密码和验证码。您愿意先暂停借卡这件事吗？","听您这么说，来路不明的钱进我卡里确实有风险，那我先不借给他。接下来该怎么核实比较稳妥？"),
            ("许先生，您决定先不借卡是非常明智的。建议您保留与朋友的聊天记录，不要代收来源不明的资金，也不要向任何人提供银行卡密码或验证码。可以让您的朋友通过自己的合法账户收取货款。如果您仍有疑虑，我们可以请网点主管协助核实情况，必要时也可以通过公安机关官方渠道咨询。至于您自己的设计业务，我们可以根据您的实际需求重新核实开户安排。您看这样处理可以吗？方便跟我说一下您接下来打算怎么做吗？","可以，我先不借卡，也不帮他代收款，聊天记录留好。要是还有疑虑，我就通过公安机关官方渠道咨询核实。")]
        for text, answer in turns:
            h.append(text)
            reply = Reply(reply=answer, state="continue", accepted=False, facts=[],
                          explanation=0, arrangement=0)
            with patch("agents.simulate", return_value=reply):
                generate(None, "", 1, cases[1], h, False, False, "manual", "平和", trace)
            self.assertNotIn("unanswered", trace[-1])
            h.append(answer)
        self.assertEqual(trace[5]["values"][3], 18)
        self.assertGreater(trace[6]["values"][3], 45)
        self.assertGreater(trace[7]["values"][3], trace[6]["values"][3])
        self.assertTrue(all(0 < n < 100 for p in trace for n in p["values"]))

    def test_withdrawal_awareness(self):
        trace = behavior.initial("急躁")
        trace[0]["fact"] = 1
        for warning in ("有些不法分子会利用他人的银行卡转移涉诈资金。",
                        "如果资金涉及诈骗，您的账户可能被冻结，甚至需要配合公安机关调查。",
                        "这种情况与一些诈骗团伙利用兼职人员转移资金的手法非常相似。"):
            p = behavior.step(0, cases[0], [warning], trace, "急躁")[0]
            self.assertGreater(p["values"][3], 12)
        p = behavior.initial("急躁")[0]
        behavior.feedback(0, p, "您说的风险我明白了，我先不取，您快帮我核实一下吧。")
        first = p["values"][3]
        self.assertGreater(first, 12)
        behavior.feedback(0, p, "明白了，这可能是在帮人转移涉诈资金，我先不取钱，也不上车。我就在网点等主管核实。")
        self.assertGreater(p["values"][3], first + 15)
        self.assertLessEqual(p["values"][3], 100)

    def test_uncertain_awareness(self):
        for answer in ("这可能是涉诈资金吗？", "您说的风险我不明白。", "我没明白您说的风险。", "我不觉得有风险。"):
            p = behavior.initial("急躁")[0]
            behavior.feedback(0, p, answer)
            self.assertLessEqual(p["values"][3], 12)
