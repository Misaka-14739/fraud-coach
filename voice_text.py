"""Normalize only the new speech fragment, before the employee edits it."""
import re
from pathlib import Path

TRANSCRIPTION_PROMPT = (
    "银行柜面员工正在用普通话与客户交流。请用简体中文和中文标点逐字转写，"
    "保留实际说出的金额、时间、姓名、否定词和口头表达，不润色、不补全，不回答问题。"
    "术语参考：取现、取款、现金支取、转账、汇款、开户、代发工资、账户流水、"
    "交易对手、资金来源、收款人、非柜面业务、网银、财付通、尽职调查、反诈劝阻。"
)

_DATA = Path(__file__).resolve().parent / "third_party" / "opencc"


def _dictionary(name):
    with (_DATA / name).open(encoding="utf-8") as source:
        return {key: first for key, first, *_ in map(str.split, source) if key}


_CHARS = _dictionary("TSCharacters.txt")
_WORDS = _dictionary("TSPhrases.txt")
# Prefer the longest phrase before falling back to individual characters.
_MATCH = re.compile("|".join(map(re.escape, sorted(_WORDS, key=len, reverse=True))) + r"|.")
_BANK = re.compile("帐户|帐号|转帐|到帐|入帐|出帐|对帐|查帐|结帐|帐单|帐面|帐务")
_PUNCT = str.maketrans(",.?!:;", "，。？！：；")
# Restrict changes to punctuation next to Chinese text. Keep numeric separators,
# timestamps, domains and other Latin-script spans intact.
_HAN = r"[\u3400-\u9fff]"
_MARK = re.compile(rf"(?<={_HAN})[,.?!:;]|[,.?!:;](?=[ \t]*{_HAN})|(?<=\d)[?!](?=$|\s)")


def normalize_speech(text):
    def simplified(match):
        token = match[0]
        return _WORDS.get(token, _CHARS.get(token, token))

    text = _MATCH.sub(simplified, text)
    text = _BANK.sub(lambda m: m[0].replace("帐", "账"), text)
    text = _MARK.sub(lambda m: m[0].translate(_PUNCT), text)
    return re.sub(rf"(?<=[，。？！：；])[ \t]+(?={_HAN}|\d)", "", text)
