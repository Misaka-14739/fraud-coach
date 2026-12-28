import unittest
from unittest.mock import patch

from training import advance, confirmed_plan, suggested_check

ANSWER = ("我明白了，这可能是利用我的账户转移涉诈资金。我先暂停取现、转账和退款，"
          "不与对方见面，保留聊天记录和转账凭证，在网点等主管协助，并通过银行官方渠道核实。")
LAST = ("陈女士，您刚才说的处理方式是正确的。您可以通过银行官方客服电话或直接在网点核实账户交易情况。"
        "如果怀疑涉及诈骗，可以拨打110报警。不要使用兼职介绍人提供的电话号码或链接。"
        "目前您先留在网点休息，我会请主管过来协助您处理，感谢您的理解与配合。")
HISTORY = ["开场","谁让您来取钱？","兼职介绍人。","有没有报酬？","有。",
           "这种情况存在被利用来转移涉诈资金的风险。我们先暂停取现，我请网点主管一起协助您核实。",
           "那我先不取了。","请保留聊天记录。","还需要通过什么官方渠道核实吗？"]


class CashClosingTests(unittest.TestCase):
    def test_cash_plan(self):
        self.assertTrue(suggested_check(HISTORY + [LAST, ANSWER]))
        self.assertTrue(confirmed_plan(0, HISTORY + [LAST, ANSWER]))

    def test_state(self):
        for state in ("continue", "success"):
            s = dict(i=0, h=HISTORY.copy(), ai=False, status="active", persona="平和", flow=True)
            with patch("training.generate", return_value=dict(state=state,reply=ANSWER)), \
                    patch("training.save", side_effect=lambda x:x):
                advance(s,dict(action="send",text=LAST),[[None]*5+["开场"]],None,None)
            self.assertEqual((s["status"],s["outcome"]),("pending","success"))

    def test_no_early_close(self):
        for answer in (ANSWER+"还需要联系谁？",ANSWER.replace("可能是","不是"),
                       ANSWER.replace("暂停","继续"),ANSWER.split("。",1)[1]):
            self.assertFalse(confirmed_plan(0,HISTORY+[LAST,answer]), answer)
        self.assertFalse(confirmed_plan(0,HISTORY+[LAST,ANSWER],[{"fact":2}]))
