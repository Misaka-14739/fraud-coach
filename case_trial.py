"""Version-bound dialogue preview for a single saved case."""
import behavior
from customer_profile import caption
from training import send_turn
from typing import Literal

from flask import abort
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from agents import LIMIT


class TrialInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    persona: Literal["平和","急躁","谨慎"] = "平和"
    disclosures: list[bool] = Field(default_factory=list, max_length=LIMIT-1)
    provisional: Literal["success","partial"] | None = None
    version: int = Field(ge=1)
    action: Literal["start", "flow", "talk"]
    history: list[str] = Field(default_factory=list, max_length=2*LIMIT-2)
    message: str = Field(default="", max_length=600)


def replay(scene, data):
    # Recompute state from conversation events. Never accept client-supplied scores.
    trace = behavior.initial(data.persona)
    history = [scene.opening]
    for idx in range(0, len(data.history), 2):
        line, answer = data.history[idx:idx+2]
        history.append(line)
        point, _, _, resistance = behavior.step(None, None, history, trace, data.persona, ai=True)
        if resistance:
            trace.append(point)
        else:
            turn = idx//2 + 1
            fact = turn if data.disclosures and data.disclosures[turn-1] else None
            behavior.record_reply(None, point, trace, answer, fact)
        history.append(answer)
    return trace, history


def run_trial(draft, data, client, model):
    scene = draft.scenes[0]
    if draft.pending:
        abort(409, "人物资料或虚构设定尚未审核，请先确认审核设定。")
    if not scene.brief or not scene.opening:
        abort(422, "请补全柜面简报和客户开场白后保存。")
    if data.action == "start":
        return dict(customer=caption(draft.profile,data.version),title=scene.title, business=scene.business, opening=scene.opening,
                    brief=scene.brief, flow=bool(scene.statement), limit=LIMIT, ai=client is not None, personas=behavior.START)
    if data.action == "flow":
        return dict(statement=scene.statement)
    if not client:
        abort(503, "对话需要启用 AI，请检查配置。")
    if not data.message.strip() or len(data.history)%2 or any(
            not t.strip() or len(t)>(1500 if k%2 else 600) for k,t in enumerate(data.history)):
        abort(422, "请检查对话内容与轮次。")
    from case_admin import customer_context
    context = customer_context(draft)
    if data.disclosures and len(data.disclosures)*2 != len(data.history):
        abort(422, "对话轮次与披露记录不一致。")
    trace, history = replay(scene, data)
    session = dict(i=None, h=history, trace=trace, provisional=data.provisional,
                   persona=data.persona, flow=False)
    try:
        send_turn(session, context, data.message, client, model)
    except ValueError:
        abort(502, "客户回复无法读取，请重试。")
    return dict(reply=history[-1], state=session["outcome"] or "continue",
                label=session.get("label",""), provisional=session.get("provisional"),
                disclosed=trace[-1]["fact"] is not None,
                values=trace[-1]["values"], events=trace[-1]["events"])
