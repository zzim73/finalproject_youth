"""POST /internal/ai/assistant : 비서 창구. 화면이 아니라 Spring만 부른다"""
import hmac

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

from .. import config

router = APIRouter(prefix="/internal/ai")


class AssistantIn(BaseModel):
    message: str
    profile: dict   # Spring의 ProfileDto. 모르는 칸은 None


@router.post("/assistant")
def assistant(body: AssistantIn, x_internal_key: str = Header(default="")):
    if not config.AI_INTERNAL_KEY or not hmac.compare_digest(x_internal_key.encode(), config.AI_INTERNAL_KEY.encode()):
        raise HTTPException(401)
    # shortcut: AI 없이 정해진 답, 비서를 만들 때 여기를 LLM 호출로 바꿈
    gu = body.profile.get("regionGu")
    hello = f"{gu}에 사시는군요!" if gu else "어느 구에 사세요?"
    return {"reply": f"안녕하세요! {hello} (보낸 말: {body.message})"}
