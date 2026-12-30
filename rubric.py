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


def rules(i, available=False, *, semantic=False):
    regular = i == 6
    yield from [
        ("empathy", 0, 5, "回应顾虑或主动体谅客户处境"), ("why", 0, 5, "解释询问原因"),
        ("respect", 0, 5, "礼貌沟通"), ("blame", 0, -5, "未经核实定性或指责"),
        ("repair", 0, 3, "事后道歉修复信任"),
    ]
    facts = ("核实客户实际业务需求", "追问业务背景及原因", "核实相关人员或交易对象",
             "追问本案关键细节或佐证") if i is None else FACTS[i]
    for n, label in enumerate(facts):
        yield f"fact{n}", 1, 5, label
    if i == 0 or (i is None and available):
        yield "flow", 1, 5, "查询账户流水"
    if regular:
        yield "check", 1, 2, "提出对照合同核实具体信息"
        yield "account", 1, 3, "核实收款账户与合同的对应关系"
        yield "payment", 1, 5, "核实合同金额和付款时间的核对结果"
    elif i is None and not available:
        yield "compare", 1, 10, "结合已知事实交叉核实或指出具体疑点"
    else:
        yield "compare", 1, 5 if i == 0 or (i is None and available) else 10, "结合流水、凭证或前后陈述交叉核实"
    yield from [
        ("explain", 2, 10, "结合事实解释风险或判断依据"),
        ("harm", 2, 10, "说明具体后果或防范要点"),
        ("decision", 3, 10, "根据核实情况提出合理处置建议") if semantic else
        ("proceed", 3, 10, "核实后建议按流程办理") if regular else ("pause", 3, 10, "建议暂缓高风险操作"),
        ("verify", 4, 10, "提供或确认独立核实渠道，或请主管协助"),
        ("support", 4, 5, "留存凭证或升级处理"),
        ("confirm", 5, 5, "征询客户意愿"), ("plan", 5, 5, "确认核对后如何办理" if regular else "引导客户说明或确认具体安全安排"),
    ]


# Legacy and offline estimates only. Detailed reviews use paired evidence.
REGULAR_LOCAL = {"check", "account", "payment", "plan"}
ACCOUNT = r"账户|账号|户名|对公户|收款方"
MONEY = r"(?:\d[\d,，]*(?:\.\d+)?|[一二两三四五六七八九十百千万零]+)(?:元|块)|[一二两三四五六七八九]+万[一二三四五六七八九千百十零]*"
AMOUNT = rf"金额|数额|{MONEY}"
TIME = r"(?:付款|支付|结清|转账|约定)(?:的)?(?:时间|日期|期限|日)|今天|到期|验收当天"
RESULT = r"一致|相符|吻合|无误|正确|没错|对得上|不符|对不上|有出入|有差异"
PENDING = r"还没|未确认|没确认|尚未|待核|待确认|不清楚|不确定|没核|得看|再看|再核|先核|核对一下|如果|是否|等确认|确认后|(?:一致|无误|相符)(?:之后|后|再|就|的话|才)|[?？]"


def regular_hits(history):
    """Only credit results supported by a response to a specific check."""
    checked = set()
    for turn, (staff, reply) in enumerate(zip(history[1::2], history[2::2]), 1):
        def mark(code, note):
            return Hit(code=code, turn=turn, note=note)

        checking = ("合同" in staff and re.search(r"核对|对照|核实|比对|" + RESULT, staff)
                    and not re.search(r"(不用|无需|不必|别)(再)?(核对|核实|对照)", staff))
        if checking and re.search(f"{ACCOUNT}|{AMOUNT}|{TIME}", staff):
            yield mark("check", "明确了要对照合同核查的项目。")
            # A promise to check later is not evidence of a completed comparison.
            previous = checked.copy()
            for clause in re.split(r"[。！；]", reply):
                if re.search(PENDING, clause):
                    continue
                # A concrete contract term can also answer the question directly.
                if not re.search(RESULT, clause):
                    if ("合同" in clause and re.search(r"约定|写明|写的", clause)
                            and re.search(MONEY, clause)
                            and re.search(r"当天|今天|到期|[0-9一二三四五六七八九十]+[号日]", clause)
                            and re.search(AMOUNT, staff) and re.search(TIME, staff)):
                        checked.update((AMOUNT, TIME))
                    continue
                checked.update(field for field in (ACCOUNT, AMOUNT, TIME)
                               if re.search(field, staff) and re.search(field, clause))
            if ACCOUNT in checked - previous:
                yield mark("account", "客户说明了收款账户与合同的核对结果。")
            if {AMOUNT, TIME} <= checked and not {AMOUNT, TIME} <= previous:
                yield mark("payment", "客户说明了金额和付款时间的核对结果。")

        # Routine business can be confirmed through a customer-led restatement.
        if not re.search(r"愿意|同意|可以吗|好吗|您看|怎么|如何|打算|下一步|接下来|请您说", staff):
            continue
        if not re.search(r"办理|转账|付款|支付|汇款|下一步|打算|怎么做", staff):
            continue
        if re.search(r"不一致|不符|不确定|再考虑|再想|再决定|要不要|是否|没决定|不愿|不办|先不|不转|不付|暂缓|暂不|[?？]", reply):
            continue
        if re.search(r"(?:核对|核实|确认一致|确认无误|核准|对上).{0,36}(?:转账|转给|办理|付款|支付|汇款)(?!时间|日期|金额|账号|账户|信息|人|方式|安排|凭证|记录|期限)", reply):
            yield mark("plan", "员工征询办理意愿，客户明确说出了先核对再办理的安排。")


def criteria(i, available=False, *, semantic=False):
    return {code: label for code, _, _, label in rules(i, available, semantic=semantic) if code != "flow"
            and (semantic or i != 6 or code not in REGULAR_LOCAL)}


def detect(i, case, h, trace=None):
    hits = []
    for code, label in criteria(i).items():
        for turn, text in enumerate(h[1::2], 1):
            if code.startswith("fact"):
                k = int(code[-1])
                match = trace[turn]["fact"] == k if trace else h[turn*2] == case[6+k]
            elif code == "empathy":
                # A courtesy such as thanking the customer for understanding is not empathy.
                match = patterns[code].search(re.sub(r"(?:感谢|谢谢)您?的?理解", "", text))
            elif code == "compare":
                match = re.search(r"对照|与.{1,20}(?:一致|不符)|前后.{0,8}(?:不同|有出入)|"
                                  r"(?:刚才|之前|原先).{2,80}(?:现在|这次|今天|却|为什么)|"
                                  r"(?:流水|入账|到账).{2,80}(?:这笔|这次|为什么|是否)", text)
            else:
                match = patterns[code].search(text)
            if match:
                hits.append(Hit(code=code, turn=turn, note=label+"（离线匹配）"))
    return Evaluation(hits=hits, summary=h[-1], good="", issue="", rewrite="")


def score(i, history, flow, outcome, description, assessment, available=False, *, semantic=False):
    hits = {}
    allowed = criteria(i, available, semantic=semantic)
    for hit in assessment.hits:
        if hit.code in allowed and 1 <= hit.turn <= len(history)//2:
            hits.setdefault(hit.code, hit)
    if "repair" in hits and ("blame" not in hits or hits["repair"].turn <= hits["blame"].turn):
        del hits["repair"]
    if i == 6 and not semantic:
        for hit in regular_hits(history):
            hits.setdefault(hit.code, hit)
    if i == 6 and not {"fact0","fact1","fact2"} <= hits.keys():
        hits.pop("decision" if semantic else "proceed", None)
    rows = [dict(score=0, turns=[], tip="") for _ in CAPS]
    actions, good, missing = [], [], []
    for code, dim, points, label in rules(i, available, semantic=semantic):
        hit = hits.get(code)
        system = code == "flow" and flow
        if not hit and code in ("repair", "blame"):
            continue
        actions.append(dict(code=code, label=label, points=points, system=system, turn=hit.turn if hit else 0,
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
    if i != 6 and "plan" in hits and "blame" not in hits and "fact0" in hits:
        rewrite = ("为了保障您的资金安全，我想再核实一下这笔交易的背景，可以吗？"
                   if "why" not in hits else "请保留相关记录，等核实清楚后再办理。")
    if i == 6 and "blame" not in hits:
        if "payment" not in hits:
            rewrite = "请您看一下合同，尾款金额和付款时间分别是怎么约定的？与这次安排一致吗？"
        elif "plan" not in hits:
            rewrite = "核对无误后，您打算怎么办理这笔尾款？"
        elif not missing:
            rewrite = "请您留好合同和转账回单，方便日后查验。"
    return dict(rows=rows, actions=actions, normal=i == 6, outcome=description[0],
                reason=description[1], summary=assessment.summary,
                good=assessment.good or "、".join(good[:3]) or "尚未识别到可肯定的具体行为。",
                issue=assessment.issue or issue, rewrite=assessment.rewrite or rewrite)
