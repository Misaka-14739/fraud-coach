"""One score per observed behaviour, capped within each dimension."""
import re
from pydantic import BaseModel

CAPS = [15, 30, 20, 10, 15, 10]
FACTS = [
    ["询问资金来源", "核实现金去向", "追问兼职与指示", "核实汇款人关系"],
    ["核实开户用途", "核实项目背景", "确认实际使用人", "询问交易规模"],
    ["核实汇款原因", "确认收款账户", "核实来电身份", "询问核验经过"],
    ["询问投资目的", "确认收款人", "核实介绍人", "核实提现经历"],
    ["询问退款原因", "确认付款要求", "核实共享情况", "核实订单或信息泄露"],
    ["询问缴费用途", "确认收款身份", "核实消息渠道", "确认本人联系情况"],
    ["核实装修用途", "确认收款对象", "核对合同凭证", "核对联系渠道"],
]
patterns = {k: re.compile(v) for k, v in {
    "empathy": "理解|体谅|着急|赶时间|辛苦|别急|不容易",
    "why": "为了.*安全|为保障|保护您|确保.*安全|例行核实",
    "respect": "您好|请问|方便|您愿意|您看|可以吗|好吗",
    "blame": "被骗了|肯定.*骗子|闭嘴|别废话|你傻|就是诈骗|必须听",
    "repair": "抱歉|不好意思|对不起|刚才.*直接",
    "compare": "登记|开户用途|合同.*一致|前后|这和|与.*不符|对照",
    "explain": "风险|不符|不一致|异常|可疑|冒充|有问题|不合理|不对劲",
    "harm": "损失|泄露|被盗|调查|追查|资金安全受到|转移资金|承担|追不回",
    "pause": "暂停|暂缓|先不|不要转|先别|关闭共享|停止|挂断",
    "proceed": "正常办理|常规流程|继续办理|按流程办理",
    "verify": "110|报警|警方|主管|负责人|官方|原来.*号码|班主任|独立核实|银行客服|经理",
    "support": "保留|留存|保存|上报|主管|经理|截图|记录下来",
    "confirm": "愿意|好吗|可以吗|您看|好不好|同意|您觉得|打算",
    "plan": "接下来|下一步|怎么做|怎么办|打算|复述",
}.items()}


class Hit(BaseModel):
    code: str
    turn: int
    note: str


class Evaluation(BaseModel):
    hits: list[Hit]
    summary: str
    good: str
    issue: str
    rewrite: str


def rules(i):
    regular = i == 6
    yield from [
        ("empathy", 0, 5, "回应客户顾虑"), ("why", 0, 5, "解释询问原因"),
        ("respect", 0, 5, "礼貌沟通"), ("blame", 0, -5, "未经核实定性或指责"),
        ("repair", 0, 3, "事后道歉修复信任"),
    ]
    for n, label in enumerate(FACTS[i]):
        yield f"fact{n}", 1, 5, label
    if i == 0:
        yield "flow", 1, 5, "查询账户流水"
    yield "compare", 1, 5 if not i else 10, "对照背景或凭证与客户说法"
    yield from [
        ("explain", 2, 10, "结合事实解释风险或判断依据"),
        ("harm", 2, 10, "说明具体后果或防范要点"),
        ("proceed", 3, 10, "核实后建议按流程办理") if regular else ("pause", 3, 10, "建议暂缓高风险操作"),
        ("verify", 4, 10, "提供独立核实渠道或请主管协助"),
        ("support", 4, 5, "留存凭证或升级处理"),
        ("confirm", 5, 5, "征询客户意愿"), ("plan", 5, 5, "请客户说明行动计划"),
    ]


def criteria(i):
    return {code: label for code, _, _, label in rules(i) if code != "flow"}


def detect(i, case, h):
    hits = []
    for code, label in criteria(i).items():
        for turn, text in enumerate(h[1::2], 1):
            if code.startswith("fact"):
                match = h[turn*2] == case[6+int(code[-1])]
            else:
                match = patterns[code].search(text)
            if match:
                hits.append(Hit(code=code, turn=turn, note=label+"（离线匹配）"))
    return Evaluation(hits=hits, summary=h[-1], good="", issue="", rewrite="")


def score(i, history, flow, outcome, description, assessment):
    hits = {}
    for hit in assessment.hits:
        if hit.code in criteria(i) and 1 <= hit.turn <= len(history)//2:
            hits.setdefault(hit.code, hit)
    if "repair" in hits and ("blame" not in hits or hits["repair"].turn <= hits["blame"].turn):
        del hits["repair"]
    if i == 6 and not {"fact0","fact1","fact2"} <= hits.keys():
        hits.pop("proceed", None)
    rows = [dict(score=0, turns=[], tip="") for _ in CAPS]
    actions, good, missing = [], [], []
    for code, dim, points, label in rules(i):
        hit = hits.get(code)
        system = code == "flow" and flow
        if not hit and code in ("repair", "blame"):
            continue
        actions.append(dict(label=label, points=points, system=system, turn=hit.turn if hit else 0,
                            note=hit.note if hit else "", dimension=dim))
        if hit or system:
            rows[dim]["score"] += points
            if hit and hit.turn not in rows[dim]["turns"]:
                rows[dim]["turns"].append(hit.turn)
            if points > 0:
                good.append(label)
        else:
            missing.append(label)
    for row, cap in zip(rows, CAPS):
        row["score"] = max(0, min(cap, row["score"]))
    if "blame" in hits:
        issue = "直接定性容易引起抵触，先说明具体疑点。"
        rewrite = "刚才我说得太直接了，抱歉。我们一起核对一下好吗？"
    else:
        issue = "可补充：" + "、".join(missing[:2]) if missing else "已覆盖预设行为，请留意实际表达是否自然。"
        rewrite = ("为了保障您的资金安全，方便说说这笔业务的用途吗？"
                   if "fact0" not in hits else "您看，我们再核实一下好吗？您接下来打算怎么做？")
    return dict(rows=rows, actions=actions, normal=i == 6, outcome=description[0],
                reason=description[1], summary=assessment.summary,
                good=assessment.good or "、".join(good[:3]) or "尚未识别到可肯定的具体行为。",
                issue=assessment.issue or issue, rewrite=assessment.rewrite or rewrite)
