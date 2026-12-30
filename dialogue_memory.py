"""Lossless, session-local context for model dialogue, including old sessions."""
import re


def conversation_context(history):
    """Group complete exchanges by speaker; never promote a question to a fact."""
    if len(history) < 2 or len(history) % 2:
        raise ValueError("Expected a customer opening and a pending employee turn")
    return {
        "客户开场": history[0],
        "本场记忆": [
            {"轮次": (k + 1) // 2, "员工原话": history[k], "客户原话": history[k + 1]}
            for k in range(1, len(history) - 1, 2)
        ],
        "当前轮次": len(history) // 2,
        "本轮员工原话": history[-1],
    }


# Detect repetitive form, not subject matter. Never supply a customer answer.
_HEDGE = re.compile(
    r"(?:说|讲|答|记)(?:不|得不|不太|不大)(?:准|清楚?|明白|上来|好)"
    r"|不(?:太|大|怎么)?(?:知道|确定|清楚|记得|了解|好说|好讲)"
    r"|(?:没法|无法|没办法)(?:确定|确认|说清楚?|讲清楚?|判断|肯定)"
    r"|没(?:什么|有)?印象|想不起(?:来)?|记不住|忘了|不详"
)
_BARE = re.compile(r"(?:我|这|那|事|个|情况|方面|也|都|还|现在|真|实在|具体|就|的|了|啊|呢|吧|呀|确实|[\W_])*")


def needs_revision(history, answer):
    """Flag a string of nonanswers, including a repeated hedge across turns."""
    hits = _HEDGE.findall(answer)
    if not hits:
        return False
    # Separate genuine limits with an explanation from boilerplate uncertainty.
    clauses = [c for c in re.split(r"[。！？；!?;]", answer) if c.strip()]
    vague = [c for c in clauses if _HEDGE.search(c)]
    if all(re.search(r"(?<!有)没(?:有)?(?:查过|问过|见过|看过|核实过|收到|谈妥)|还在等|尚未核实", c)
           for c in vague):
        return False
    if len(hits) >= 2 or _BARE.fullmatch(_HEDGE.sub("", answer)):
        return True
    # Several questions echoed under one hedge can hide behind a useful first sentence.
    for sentence in vague:
        prefix = sentence[:_HEDGE.search(sentence).start()]
        questions = re.findall(r"为什么|怎么|多少|哪里|哪[儿里个种天]|什么时候|有没有|能不能|是否|是不是|谁", prefix)
        if len(questions) >= 2 and re.search(r"、|还有|以及|和|跟|再加上|都", sentence):
            return True
    # Distinguish a repeated short dodge from a qualified, substantive answer.
    return (len(history) >= 4 and bool(_HEDGE.search(history[-2]))
            and len(clauses) == 1 and len(answer) <= 30
            and not re.search(r"因为|但是|不过|只知道|只记得|没查|没看|没问|没核实", answer))
