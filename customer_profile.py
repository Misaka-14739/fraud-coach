"""Customer facts for imported cases. Visibility is opt-in and versioned."""
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

LABELS = {"salutation":"称呼", "gender":"性别", "age":"年龄", "occupation":"职业"}


class Attribute(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    value: str = Field(min_length=1, max_length=24)
    origin: Literal["原文", "虚构"]
    visible: bool = False


def valid(key, value):
    if key == "age":
        return bool(re.fullmatch(r"[1-9][0-9]{0,2}岁",value)) and int(value[:-1]) <= 120
    if key == "gender":
        return value in ("男","女")
    return key in LABELS and not re.search(r"[\r\n<>]", value)


def supported(key, value, text):
    if key == "age":
        return bool(re.search(r"(?<!\d)" + re.escape(value), text))
    if key == "gender":
        return bool(re.search(r"(?:性别[为：: ]*|^|[\s，,（(、])"+value+r"(?=性|$|[\s，,）)、。])",text))
    return value in text


def suggestions(data, text):
    profile = {}
    for key in LABELS:
        value = data.pop(key, "")
        if value and valid(key,value) and supported(key,value,text):
            profile[key] = dict(value=value,origin="原文",visible=True)
    return profile


def caption(profile, version):
    shown = [profile[key].value for key in LABELS if key in profile and profile[key].visible]
    if not shown:
        return f"模拟客户 · v{version}"
    if "salutation" not in profile or not profile["salutation"].visible:
        shown.insert(0,"模拟客户")
    return " · ".join(shown)
