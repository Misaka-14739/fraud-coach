"""Deterministic teaching signals. These are simulated, not psychological measures."""
import re
from rubric import patterns

# Trust, anxiety, defensiveness, risk awareness, cooperation.
START = {
    "平和": [58, 45, 34, 18, 58],
    "急躁": [43, 78, 51, 12, 40],
    "谨慎": [36, 54, 72, 22, 36],
}
EFFECTS = {
    "直接指责": (-22, 14, 24, 0, -22),
    "重复提问": (-8, 7, 10, 0, -9),
    "道歉修复": (15, -10, -18, 0, 14),
    "回应顾虑": (7, -8, -6, 0, 6),
    "说明核查原因": (9, -5, -10, 0, 10),
    "礼貌询问": (3, -1, -3, 0, 3),
    "核查新线索": (3, -2, -3, 0, 4),
    "提示风险": (2, 4, -2, 12, 3),
    "说明具体后果": (3, 5, -3, 15, 5),
    "提供核实途径": (7, -10, -6, 7, 9),
    "确认办理方式": (5, -8, -5, 0, 7),
}
# Topic matchers for the built-in scenarios.
EXTRA = [
    ["谁打的款|哪里来|哪儿来|怎么来的|谁汇", "给哪位|交给|干啥|做啥|用作|用在哪|拿去", "工作|雇主", "熟人|认识|对方是谁", "聊天|截图|信息记录", "报酬|好处|酬劳|佣金|辛苦费|提成"],
    ["做什么|用来收", "证明|作品|职业", "使用|转借", "流水|限额"],
    ["怎么了|干嘛", "汇给|打给", "来电|对方是谁", "回拨|查证"],
    ["项目|投资", "打给|汇给", "见过|截止", "取钱|提过"],
    ["退款|赔偿", "交钱|收费", "来电|投屏", "密码|查过"],
    ["交费|缴费", "转给|打给", "微信|怎么说", "回拨|致电"],
    ["尾款|干嘛", "汇给|打给", "材料|单据", "查证|核对过"],
]


def initial(persona):
    return [{"values": START[persona][:], "events": ["开场"], "fact": None}]


def adjusted(previous, events):
    """Diminishing returns near extremes. Resist stacking routine courtesies."""
    values = []
    for k, v in enumerate(previous["values"]):
        change = sum(EFFECTS[e][k] for e in events)
        if k != 3 and not {"直接指责", "重复提问", "道歉修复"}.intersection(events):
            change = max(-10, min(10, change))
            room = 100 - v if change > 0 else v
            change = round(change * min(1, room / 65))
        values.append(max(0, min(100, v + change)))
    return values


def feedback(i, point, answer):
    """Use the customer's own words after the reply, independently of scoring."""
    if i == 6:
        return
    values = point["values"]
    if re.search("没什么风险|没有风险|没风险|不信|不会被骗|不可能是|不觉得|不是骗子|不认为", answer):
        values[3] = max(0, values[3] - 12)
        return
    if re.search("如果|假如|您是说|你是说|会不会|有风险吗|什么风险", answer):
        return
    # A follow-up question does not cancel an earlier affirmative statement.
    statements = "。".join(part for part in re.split(r"[。！!]", answer)
                          if not re.search(r"[?？]|没明白|不明白|没听懂|不懂|不了解|不太明白|不理解", part))
    acknowledged = re.search(
        "确实.{0,6}(?:风险|冒充|不对劲|危险|可疑)|"
        "(?:明白|原来|看来|可能|担心).{0,18}(?:诈骗|涉诈|冒充|损失|被骗|风险|盗用)|"
        "风险[，, ]{0,2}我(?:已经|也|都)?(?:明白|懂|清楚|理解)了|我也觉得不对劲", statements)
    if acknowledged:
        values[3] += round((100 - values[3]) * .40)
    if re.search("[?？]|再想想|还没决定|还是要|不愿|不想|不打算|不用核实", answer):
        return
    pauses = re.search("先不|暂不|不再|暂停|暂缓|不借|不转|挂断|关闭共享", answer)
    acts = re.search("核实|报警|联系|求助|留好|保留|留存|自己保管|核对", answer)
    if pauses and acts and (acknowledged or values[3] >= 40):
        values[3] += round((100 - values[3]) * .25)
        values[4] += round((100 - values[4]) * .20)


def routine_question(text):
    return bool(re.search(r"身份证|银行卡|证件", text) and
                re.search(r"带|携|出示|拿出来|给我看|在身上|在身边", text))


def step(i, case, history, trace, persona, *, ai=False):
    text = history[-1]
    previous = trace[-1]
    known = {p["fact"]: j for j, p in enumerate(trace) if p["fact"] is not None}
    for j, prior in enumerate(trace):
        for extra in prior.get("extra_facts", []):
            known.setdefault(extra, j)
    # Custom drafts have free-text clues, not the seven indexed topic tables.
    # The model flags actual disclosures; use their turn as the trace key.
    if i is None:
        topic = len(trace) if re.search(r"[?？]|请问|想问|方便|谁|多少|哪里|什么|是否|怎么|多久|说说|了解", text) else None
    else:
        matches = []
        for k, extra in enumerate(EXTRA[i]):
            if re.search(extra, text) or (k < 4 and re.search(case[12+k], text)):
                matches.append(k)
        if i == 0 and 5 in matches and 2 in known:
            matches.insert(0, 5)
        if i == 0 and 4 in matches and 2 in known and re.search("看|出示|展示", text):
            matches.insert(0, 4)
        topic = next((k for k in matches if k not in known), None)
    def hit(key):
        return patterns[key].search(text)
    def clean(s):
        return re.sub(r"[^\w]", "", s)
    repeat = clean(text) == clean(history[-3]) if len(history) >= 4 else False
    if (hit("explain") or hit("pause") or hit("proceed") or hit("plan")) and not re.search(
            "请问|想问|能否|方便|能.*看|谁|哪里|什么|有没有|是否", text):
        topic = None
    # An unanswered follow-up should not trigger a canned refusal.
    routine = ai and routine_question(text)
    if ai and (routine or previous.get("unresolved") or
               (repeat and previous["fact"] is None and "直接指责" not in previous["events"])):
        repeat = False
    events = []
    if (hit("blame") or re.search("肯定被骗|你就是|别啰嗦", text)) and not re.search("可能|担心|不一定|并非|不是说", text):
        events.append("直接指责")
    elif repeat and clean(text) and not hit("plan"):
        events.append("重复提问")
    else:
        if hit("repair") and any(set(p["events"]) & {"直接指责","重复提问"} for p in trace[-2:]):
            events.append("道歉修复")
        if hit("empathy"):
            events.append("回应顾虑")
        if hit("why") or re.search("为了?保障.*安全|为了?您的.*安全", text):
            events.append("说明核查原因")
        elif hit("respect"):
            events.append("礼貌询问")
        if topic is not None:
            events.append("核查新线索")
        withdrawal_warning = i == 0 and re.search(
            r"利用.{0,12}(?:银行卡|兼职人员).{0,8}转移(?:涉诈)?资金|"
            r"资金涉及诈骗.{0,20}(?:冻结|调查)", text)
        if known and i != 6 and (withdrawal_warning or (
                hit("explain") and (hit("harm") or re.search("风险|冒充|诈骗|危险|可疑", text)))):
            events.append("说明具体后果" if hit("harm") else "提示风险")
        if hit("verify") and (hit("pause") or re.search("建议|可以|请|一起", text)):
            events.append("提供核实途径")
        if i == 6 and hit("proceed") and {0,1,2} <= known.keys():
            events.append("确认办理方式")
    values = adjusted(previous, events)
    trust, _, guard, _, willing = values
    point = dict(values=values, events=events or ["继续沟通"], fact=None)
    resistance = None
    if "直接指责" in events:
        resistance = "leave" if "直接指责" in previous["events"] else "object"
    elif "重复提问" in events:
        resistance = "leave" if "重复提问" in previous["events"] and willing < 30 else "repeat"
    elif not routine and (guard >= 75 or willing < 25 or (
        persona == "谨慎" and len(trace) <= 2 and not any(
            "说明核查原因" in e for e in [p["events"] for p in trace]+[events]))):
        resistance = "why"
    elif topic == 2 and i not in (None, 6) and (not known or trust < 43 or guard > 60):
        resistance = "private"
    elif i == 0 and topic in (4,5) and (2 not in known or trust < (50 if topic == 4 else 43)):
        resistance = "private"
    if routine and resistance == "private":
        # Still answer the document check without providing the protected clue.
        resistance, topic = None, None
    if resistance and "核查新线索" in events:
        events.remove("核查新线索")
        point["events"] = events or ["客户仍有顾虑"]
        point["values"] = adjusted(previous, events)
    if not resistance and "核查新线索" in events:
        # Keep the tentative reaction for the customer prompt. Finalize after disclosure.
        point["unanswered"] = adjusted(previous, [e for e in events if e != "核查新线索"])
    return point, known, topic, resistance


def related_topics(i, case, history, trace, persona, primary):
    """Check each clause against the same pre-turn disclosure gates."""
    topics = [primary] if primary is not None else []
    for part in re.split(r"[，,。；;？?！!、]|以及|另外|还有|和(?=用途|来源|收款|资金|谁|转给)", history[-1]):
        if not part.strip() or part == history[-1]:
            continue
        _, _, k, blocked = step(i, case, history[:-1]+[part], trace, persona, ai=True)
        if not blocked and k is not None and k not in topics:
            topics.append(k)
    return topics


def clue(i, case, topic):
    if topic is None:
        return None
    if i == 0:
        if topic == 2:
            return "是介绍兼职的人在手机上催我，让我赶快办好。"
        if topic == 4:
            return "聊天记录我留着呢，可以给您看这段兼职消息。"
        if topic == 5:
            return "他说办完就给我一笔辛苦费。"
    return case[6+topic]


RESPONSES = {
    "leave": "我不谈了，我走了，换一家办！",
    "object": "您还没听我说完，怎么就下结论了？",
    "repeat": "这个问题刚问过了，为什么还要问一遍？",
    "why": "我想先知道，为什么需要问这些？",
    "private": "这事有点私密。您先跟我说说要核实什么吧。",
}

def record_reply(i, point, trace, answer, fact=None):
    """Finalize tentative event changes after the actual customer response."""
    unanswered = point.pop("unanswered", None)
    if fact is not None:
        point["fact"] = fact
    elif unanswered is not None:
        point["values"] = unanswered
        if i is None:
            point["events"] = [e for e in point["events"] if e != "核查新线索"] or ["继续沟通"]
    feedback(i, point, answer)
    trace.append(point)
