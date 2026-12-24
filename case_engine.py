"""Generate a case once and keep the complete snapshot on the server."""
import json
import random
import re
from pathlib import Path

LEVELS = ("初级", "中级", "高级")
FIELDS = {"amount", "job", "age", "time", "name"}
CONFIG = Path(__file__).with_name("templates.json")


def read_templates(path=CONFIG):
    data = json.loads(path.read_text(encoding="utf-8"))
    for key, item in data.items():
        if not re.fullmatch(r"[a-z][a-z0-9_-]*", key):
            raise ValueError(key)
        base = item["base"]
        if type(base) is not int or not 0 <= base <= 6:
            raise ValueError(f"{key} 业务类型无效")
        for field in ("age", "amount"):
            low, high = item[field]
            if not (type(low) is int and type(high) is int and 0 < low <= high):
                raise ValueError(f"{key} {field} 范围无效")
        if "0" not in item["facts"]:
            raise ValueError(f"{key} 缺少交易背景")
        for pool in [item["jobs"], item["openings"], *item["facts"].values()]:
            if not isinstance(pool, list) or not pool or not all(isinstance(x, str) and x.strip() for x in pool):
                raise ValueError(f"{key} 选项为空")
        if not set(item["facts"]) <= {"0","1","2","3"}:
            raise ValueError(f"{key} 线索编号无效")
        for text in [item["brief"], item["short"], *item["openings"],
                     *(v for pool in item["facts"].values() for v in pool)]:
            if re.search("[{}]", re.sub(r"{(" + "|".join(FIELDS) + ")}", "", text)):
                raise ValueError(f"{key} 占位符无效")
    return data


TEMPLATES = read_templates()


def generate_case(cases, key, level, rng=None):
    rng = rng or random.SystemRandom()
    spec = TEMPLATES[key]
    case = cases[spec["base"]].copy()
    amount = rng.randint(*spec["amount"]) * 100
    role = rng.choice(spec["jobs"])
    name = rng.choice("赵钱孙李周吴郑王林许马陈刘张杨何朱唐") + rng.choice(["先生", "女士"])
    values = dict(amount=f"{amount:,}", job=role, age=rng.randint(*spec["age"]),
                  time=f"{rng.randint(9, 11)}:{rng.randrange(60):02d}", name=name)
    case[0] = spec["title"]
    case[2] = level
    case[3] = f"{name} · {values['age']} 岁 · {role}"
    case[4] = spec["brief"].format(**values)
    case[5] = rng.choice(spec["openings"]).format(**values)
    for n, choices in spec["facts"].items():
        case[6+int(n)] = rng.choice(choices).format(**values)
    if spec["base"] == 0:
        case[16] = "近一周有三笔小额消费。今天 {time} 收到个人跨行转账 {amount} 元。".format(**values)
    if level == "初级":
        case[4] += "　核查提示：" + spec["hint"]
    if level == "高级":
        case[4] = spec["short"].format(**values)
    return case
