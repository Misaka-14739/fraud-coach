"""Offline regression fixtures for v1.9-B. No live model or account required."""
import json
import unittest

import agents
import behavior
from app import cases
from test_case_generation import fake_client
from test_trial import dynamic_reply
from training import confirmed_plan, send_turn, settle_turn


ADVICE = "现金交出去很难追回，建议先暂停取现，通过原有联系方式联系朋友，再到车管所核实车辆。"
PLAN = "现金交出去难追回，我先不取现，按原有联系方式联系朋友，再去车管所核实。"


def session():
    return dict(i=None, h=["您好","取多少？","三万。","用途是什么？","买二手车。"],
                trace=behavior.initial("平和")+[
                    dict(values=[60,40,30,20,60],events=[],fact=k) for k in (1,2)],
                persona="平和",flow=False,status="active",outcome=None)


class DialogueTests(unittest.TestCase):
    def test_routine_followup_uses_model_and_history(self):
        question="身份证和银行卡带了吗？您要取多少？"
        h=["您好",question,"我想取三万。",question]
        trace=behavior.initial("谨慎")
        trace.append(dict(values=[40,50,74,20,40],events=[],fact=1))
        calls=[]
        answer=dynamic_reply("身份证带了，银行卡也带着。取三万。")
        with fake_client(answer,calls) as client:
            result=agents.generate(client,"mock",None,{"线索":"取三万"},h,False,False,"manual","谨慎",trace)
        self.assertEqual(result["reply"],answer["reply"])
        self.assertEqual(len(calls),1)
        data=json.loads(calls[0]["messages"][1]["content"])
        self.assertEqual(data["本轮员工原话"],question)
        self.assertEqual(data["本场记忆"][-1]["客户原话"],h[-2])
        self.assertIsNone(trace[-1]["fact"])

    def test_multiple_topics_and_privacy(self):
        trace=behavior.initial("平和")
        calls=[]
        response=dynamic_reply("今天到账的，取出来交给接我的人。",disclosed=True,disclosed_topics=[0,1,5])
        with fake_client(response,calls) as client:
            agents.generate(client,"mock",0,cases[0],["您好","资金来源和用途？有报酬吗？"],
                            False,False,"manual","平和",trace)
        data=json.loads(calls[0]["messages"][1]["content"])
        self.assertEqual(data["线索"],cases[0][6])
        self.assertEqual(data["其他可用线索"],{"1":cases[0][7]})
        self.assertEqual(trace[-1]["extra_facts"],[1])
        self.assertEqual(behavior.step(0,cases[0],["用途"],trace,"平和")[1],{0:1,1:1})

    def test_model_cannot_override_customer_question(self):
        for suffix in ["我该找谁核实","还要留哪些凭证","我还有一个问题","但我还是想取钱","你能帮我吗？"]:
            with self.subTest(suffix=suffix):
                s=session()
                s["h"].extend([ADVICE,PLAN+suffix])
                settle_turn(s,dict(state="success",label="成功劝阻"),ADVICE)
                self.assertEqual(s["status"],"active")
                self.assertNotIn("provisional",s)
                self.assertFalse(confirmed_plan(None,s["h"]))

    def test_disclosure_and_unresolved_block_fallback_and_manual_grade(self):
        for flag in ("unresolved","disclosed"):
            s=session()
            answer=dynamic_reply(PLAN,state="success",accepted=True,facts=[1,2],
                                 explanation=3,arrangement=3,**{flag:True})
            with fake_client(answer,[]) as client:
                send_turn(s,{"线索":"购车"},ADVICE,client,"mock")
            self.assertEqual(s["status"],"active")
            self.assertFalse(confirmed_plan(None,s["h"],s["trace"]))

    def test_resolved_without_model_turn_references(self):
        s=session()
        with fake_client(dynamic_reply(PLAN+"但要找谁核实",unresolved=True),[]) as client:
            send_turn(s,{"线索":"购车"},ADVICE,client,"mock")
        self.assertEqual(s["status"],"active")
        with fake_client(dynamic_reply("我知道怎么核实了。"+PLAN),[]) as client:
            send_turn(s,{"线索":"购车"},"请直接联系车管所核实。",client,"mock")
        self.assertEqual((s["status"],s["outcome"]),("pending","success"))

    def test_customer_led_confirmation(self):
        s=session()
        s["h"]+=["您联系过车管所核实吗？","没有。","有诈骗风险，请先暂停取现。",PLAN]
        settle_turn(s,dict(state="continue"),s["h"][-2])
        self.assertEqual(s["provisional"],"success")
        s["h"]+=["建议您联系车管所核实。","好的，我会按您说的做。"]
        settle_turn(s,dict(state="continue"),s["h"][-2])
        self.assertEqual(s["outcome"],"success")

    def test_plan_across_last_question(self):
        h=session()["h"]+[ADVICE,"我知道有风险，先不取现。该找谁核实？",
                          "建议您直接向车管所核实。","好，我会联系车管所核实。"]
        self.assertTrue(confirmed_plan(None,h))
        self.assertFalse(confirmed_plan(None,h[:-1]+["我会联系车管所核实，但我还是要取钱。"]))
        self.assertFalse(confirmed_plan(None,h[:-1]+["好的。"]))
        self.assertFalse(confirmed_plan(None,h[:-2]+["再想想。",h[-1]]))

    def test_handoff_and_round_limit(self):
        for text in ("主管接手，那我还要做什么", "好的，谢谢。"):
            reply=agents.Reply(reply=text,state="handoff",accepted=True,arrangement=3,
                               explanation=2,facts=[1,2])
            self.assertEqual(agents.decide(reply,3,False),"continue")
            reply.state="success"
            self.assertEqual(agents.decide(reply,agents.LIMIT,False),"limit")


class DialogueContinuityTests(unittest.TestCase):
    def test_followup_keeps_speakers_and_approved_details_separate(self):
        h = ["您好，我想取5万元。", "您为什么用现金？",
             "我打算当面给，别的我说不准。", "是对方要求付现金吗？电话也是他打来的吗？"]
        case = {"线索": "买保健品", "已审核设定": "来电的是销售人员。"}
        calls = []
        with fake_client(dynamic_reply("电话是销售打的。现金是我自己的打算。"), calls) as client:
            agents.generate(client, "mock", None, case, h, False, False, "manual", "平和")
        self.assertEqual(len(calls), 1)
        data = json.loads(calls[0]["messages"][1]["content"])
        self.assertEqual(data["已审核设定"], case["已审核设定"])
        self.assertEqual(data["本场记忆"], [{"轮次":1,"员工原话":h[1],"客户原话":h[2]}])
        self.assertEqual(data["本轮员工原话"], h[-1])
        self.assertNotIn("本轮表达提示", data)

    def test_health_product_optional_closing_turn(self):
        s = session()
        s.pop("trace")
        s["h"] = ["您好，我想取5万元。", "用途？", "买保健品。", "什么产品？", "复合维生素片。",
                  "如何付款？", "打算当面给现金。", "谁来的电话？", "销售人员。"]
        advice = "当面交现金有风险，先暂停取现，通过市场监管部门的正规渠道核实商家及产品信息。您看这样安排可以吗？"
        plan = "我先不取钱，也不急着付款，回去和家人商量，再通过市场监管部门的正规渠道核实商家和产品。"
        s["h"].extend([advice, plan])
        settle_turn(s, dict(state="success", label="成功劝阻"), advice)
        self.assertEqual((s["status"], s["provisional"]), ("active", "success"))
        followup = "请保留通话记录，您接下来准备怎么处理这件事呢？"
        s["h"].extend([followup, plan])
        settle_turn(s, dict(state="success", label="成功劝阻"), followup)
        self.assertEqual((s["status"], s["outcome"]), ("pending", "success"))


class MemoryTests(unittest.TestCase):
    def test_context_survives_resume_without_truncation(self):
        from dialogue_memory import conversation_context
        h = ["您好", "您和他认识十年？", "我没这么说。" + "这件事我想再看看。" * 20 + "上个月才认识。",
             "是他要现金吗？", "是我自己想付现金。", "那您认识他多久？"]
        ctx = conversation_context(json.loads(json.dumps(h)))
        self.assertEqual(ctx["客户开场"], h[0])
        self.assertEqual(ctx["当前轮次"], 3)
        self.assertEqual([x["客户原话"] for x in ctx["本场记忆"]], h[2::2])
        self.assertEqual([x["员工原话"] for x in ctx["本场记忆"]], h[1:-1:2])
        self.assertEqual(ctx["本轮员工原话"], h[-1])

    def test_no_memory_leaks_between_runs(self):
        from dialogue_memory import conversation_context
        conversation_context(["您好","用途？","买保健品。","谁推荐的？"])
        self.assertEqual(conversation_context(["您好","开户吗？"])["本场记忆"], [])

    def test_no_scripted_details_for_shopping_or_unseen_scenarios(self):
        for subject, question in [("买保健品", "您通过什么渠道了解到的？认识多久？为什么用现金？"),
                                  ("订制乐器", "您上次试琴时觉得手感如何？")]:
            role = {"背景":subject, "已审核设定":"销售人员介绍，打算当面交现金。", "线索":"已设定"}
            h = ["您好", "您要做什么？", subject, question]
            calls = []
            answer = "这是模型原话。"
            with fake_client(dynamic_reply(answer), calls) as client:
                result = agents.generate(client, "mock", None, role, h, False, False, "manual", "平和")
            self.assertEqual(len(calls), 1)
            self.assertEqual(result["reply"], answer)
            data = json.loads(calls[0]["messages"][1]["content"])
            self.assertEqual(data["本轮员工原话"], question)
            self.assertEqual(data["已审核设定"], role["已审核设定"])
            self.assertNotIn("可选生活细节", str(calls))
            self.assertNotIn("大约半个月", str(calls))

    def test_invalid_history(self):
        from dialogue_memory import conversation_context
        for h in ([], ["您好"], ["您好", "问题", "已答"]):
            with self.assertRaises(ValueError):
                conversation_context(h)


class StructuredSpeechTests(unittest.TestCase):
    def test_product_and_first_contact_are_one_saved_turn(self):
        s = session()
        s["h"] = ["我想取5万。", "用途？", "想买保健品。"]
        s["trace"] = s["trace"][:2]
        role = {"线索":"销售人员推荐", "已审核设定":"复合维生素片"}
        q = "保健品具体叫什么名字？您是通过什么渠道了解到的？"
        parts = [{"kind":"已有信息", "speech":"我想买复合维生素片。"},
                 {"kind":"生活自述", "speech":"逛街时听人介绍的。"}]
        calls = []
        with fake_client(dynamic_reply(parts, disclosed=True), calls) as client:
            send_turn(s, role, q, client, "mock")
        self.assertEqual(len(calls), 1)
        schema = calls[0]["response_format"]["json_schema"]["schema"]
        self.assertEqual(schema["properties"]["reply"]["type"], "array")
        self.assertNotIn("逛街", str(calls))
        expected = "".join(part["speech"] for part in parts)
        self.assertEqual(s["h"][-2:], [q, expected])
        self.assertEqual(len(s["trace"]), 3)
        self.assertNotIn("生活自述", str(s))
        s = json.loads(json.dumps(s))
        with fake_client(dynamic_reply([{"kind":"已有信息","speech":"是逛街的时候。"}]), calls) as client:
            send_turn(s, role, "是网上看到的吗？", client, "mock")
        data = json.loads(calls[1]["messages"][1]["content"])
        self.assertEqual(data["本场记忆"][-1]["客户原话"], expected)
        self.assertEqual(data["已审核设定"], role["已审核设定"])

    def test_concern_in_last_part_prevents_early_close(self):
        s = session()
        answer = dynamic_reply([{"kind":"交流回应","speech":PLAN},
                                {"kind":"核实边界","speech":"我还要带什么材料吗？"}],
                               state="success", facts=[1,2], explanation=3, arrangement=3, accepted=True)
        with fake_client(answer, []) as client:
            send_turn(s, {"线索":"购车"}, ADVICE, client, "mock")
        self.assertEqual(s["status"], "active")
        self.assertNotIn("provisional", s)

    def test_reject_empty_or_overlong_combined_reply(self):
        for speech in ([], [{"kind":"生活自述","speech":"  "}],
                       [{"kind":"交流回应","speech":"好"*800}]*2):
            with self.assertRaises(ValueError):
                agents.DynamicReply.model_validate(dynamic_reply(speech))


class ImprovisationTests(unittest.TestCase):
    question = "有没有亲眼见过产品？看过包装或说明书吗？查过市场价格吗？和家里人商量过吗？"
    vague = ("我说不准有没有亲眼见过实物，包装和说明书的情况我也说不清。"
             "我是否查过市场价格，现在说不准。我有没有跟家里人商量过，也说不清了。")

    def test_screenshot_and_prior_turn(self):
        from dialogue_memory import needs_revision
        h = ["您好", self.question]
        self.assertTrue(needs_revision(h, self.vague))
        self.assertTrue(needs_revision(h, "这个我也不太确定。"))
        self.assertTrue(needs_revision(h + ["我记不清具体日子。", "什么时候？"], "哪天去的我也说不准。"))
        self.assertFalse(needs_revision(h, "我没查过，所以真假我不确定。"))
        self.assertFalse(needs_revision(h, "我只看过包装，没细读说明书。"))
        self.assertFalse(needs_revision(h, "我跟家人谈过了，他们也不确定商家是否合法。"))

    def test_one_rewrite_and_only_final_reply_is_saved(self):
        from unittest.mock import Mock
        s = session()
        old = len(s["trace"])
        role = {"线索":"购买保健品", "已审核设定":"只看过包装"}
        draft = dynamic_reply(self.vague, disclosed=True, unresolved=True)
        revised = dynamic_reply([{"kind":"已有信息", "speech":"只看过包装。"},
                                 {"kind":"生活自述", "speech":"没比过价，还没和家里商量。"}])
        client = Mock()
        def response(value):
            return Mock(choices=[Mock(message=Mock(parsed=agents.DynamicReply.model_validate(value)))])
        parse = client.chat.completions.parse
        parse.side_effect = [response(draft), response(revised)]
        send_turn(s, role, self.question, client, "mock")
        self.assertEqual(parse.call_count, 2)
        first, second = [c.kwargs["messages"] for c in parse.call_args_list]
        self.assertEqual(first[1], second[1])
        self.assertIn(agents.REVISE, second[0]["content"])
        self.assertNotIn(self.vague, str(second))
        self.assertEqual(s["h"][-2:], [self.question, "只看过包装。没比过价，还没和家里商量。"])
        self.assertEqual(len(s["trace"]), old+1)
        self.assertIsNone(s["trace"][-1]["fact"])
        self.assertFalse(s["trace"][-1].get("unresolved"))

    def test_second_vague_answer_leaves_session_intact(self):
        from werkzeug.exceptions import BadGateway
        s = session()
        before = json.loads(json.dumps(s))
        calls = []
        with fake_client(dynamic_reply([{"kind":"核实边界","speech":self.vague}]),calls) as client:
            with self.assertRaises(BadGateway):
                send_turn(s, {"线索":"购买保健品"}, self.question, client, "mock")
        self.assertEqual(len(calls), 2)
        self.assertEqual(s, before)


class PaymentContextTests(unittest.TestCase):
    grouped = ("我当初开户是用于村分红款和日常收支，不是用来代发工资的。"
               "至于为什么选这个账户收借款、车的总价是多少，还有为什么只取三万元，我现在说不清楚。")
    follow = "车的总价我现在说不准，这三万元具体算定金还是车款，我也没法确定。"

    def test_grouped_and_rephrased_dodges(self):
        from dialogue_memory import needs_revision
        h = ["我想取三万。", "开户用途、总价和付款安排？"]
        self.assertTrue(needs_revision(h, self.grouped))
        self.assertTrue(needs_revision(h + [self.grouped, "总价多少？这笔算什么？"], self.follow))
        self.assertTrue(needs_revision(h, "在哪交钱、什么时候交货、能不能开票，我都说不清。"))
        self.assertFalse(needs_revision(h, "我没见过原件，真假没法确定。还没查过登记，我也不知道有没有抵押。"))
        self.assertFalse(needs_revision(h, "正式价格还没谈妥，我预算四万多，今天想先付一部分。"))

    def test_repair_in_resumed_session(self):
        from unittest.mock import Mock
        s = session()
        s["h"].extend(["车价和付款安排呢？", self.grouped])
        s["trace"].append(dict(values=[60,40,30,20,60],events=[],fact=None))
        role = {"线索":"朋友借款五万元", "已审核设定":"取三万元买二手车"}
        revised = "我的预算是四万八，这三万是准备先付的一部分。"
        client = Mock()
        parse = client.chat.completions.parse
        parse.side_effect = [Mock(choices=[Mock(message=Mock(parsed=agents.DynamicReply.model_validate(
            dynamic_reply([dict(kind="生活自述",speech=t)]))))]) for t in (self.follow, revised)]
        send_turn(s, role, "总价多少？这三万算什么？", client, "mock")
        self.assertEqual(parse.call_count, 2)
        self.assertEqual(s["h"][-1], revised)
        self.assertNotIn(self.follow, str(s))
        self.assertNotIn("四万八", str(parse.call_args_list))
        self.assertIn("个人预算", parse.call_args.kwargs["messages"][0]["content"])
        self.assertEqual(s["status"], "active")
