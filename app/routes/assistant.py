"""POST /internal/ai/assistant : 비서 창구. 화면이 아니라 Spring만 부른다"""
import hmac
import json
import logging
from collections.abc import Iterator
from typing import Literal

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from .. import config, secretary

router = APIRouter(prefix="/internal/ai")


class AssistantIn(BaseModel):
    message: str
    profile: dict   # Spring의 ProfileDto. 모르는 칸은 None
    policyNo: str | None = None   # 화면에서 고른 정책
    want: Literal["서류", "소개"] | None = None   # 고른 정책으로 할 일. 없으면 서류


@router.post("/assistant")
def assistant(body: AssistantIn, x_internal_key: str = Header(default="")):
    if not config.AI_INTERNAL_KEY or not hmac.compare_digest(x_internal_key.encode(), config.AI_INTERNAL_KEY.encode()):
        raise HTTPException(401)
    return StreamingResponse(lines(body), media_type="text/event-stream")


def lines(body: AssistantIn) -> Iterator[str]:
    """비서의 소식을 생기는 대로 한 묶음씩(SSE). 마지막은 답 전체(done)거나 실패(error)"""
    def news():
        yield "done", (yield from secretary.talk(body.message, body.profile, body.policyNo, body.want))
    try:
        for name, data in news():
            yield f"event: {name}\ndata: {json.dumps(data)}\n\n"
    except Exception:   # 이미 보내기 시작해서 500으로 바꿀 수 없다
        logging.exception("비서가 답하다 실패함")
        yield f"event: error\ndata: {json.dumps({'code': 'AI_FAILED', 'message': 'AI 응답에 실패했어요.'})}\n\n"
