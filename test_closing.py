import unittest

from agents import Reply, decide, LIMIT
from training import current_clue, confirmed_plan


class ClosingTests(unittest.TestCase):
    def test_align_and_deduplicate(self):
        history = ["开场", "问", "答", "问", "答"]
        points = [{"events": ["开场"], "fact": None}, {"fact": 0}]
        self.assertFalse(current_clue(history, points))
        self.assertFalse(current_clue(history, points + [{"fact": 0}]))
        self.assertTrue(current_clue(history, points + [{"fact": 1}]))
        self.assertTrue(current_clue(history, points + [{"fact": 2}]))

    def test_open_request_blocks_both_paths(self):
        for request in ("麻烦您帮我确认屏幕共享和账户情况", "请您核对一下扣款记录",
                        "请帮我查看账户交易"):
            with self.subTest(request=request):
                text = "这可能是诈骗，我先不付款，会联系官方客服核实。" + request + "。"
                reply = Reply(reply=text, state="success", facts=[1,2], accepted=True,
                              explanation=2, arrangement=3)
                self.assertEqual(decide(reply,3,False),"continue")
                self.assertEqual(decide(reply,LIMIT,False),"limit")
                history = ["开场","甲","乙","丙","丁","有诈骗风险，先暂停，请联系官方客服核实。",text]
                self.assertFalse(confirmed_plan(4,history))

    def test_customer_self_check(self):
        for text in ("我先不付款，自己通过官方平台核对账户交易。",
                     "不用麻烦您帮我查一下账户，我会自己联系官方客服核实。"):
            reply = Reply(reply=text, state="success", facts=[1,2], accepted=True,
                          explanation=2, arrangement=3)
            self.assertEqual(decide(reply,3,False),"success")
