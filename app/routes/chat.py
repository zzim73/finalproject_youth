"""POST /api/chat : 청년몽땅 AI 채팅 (OpenAI chat/completions)"""
from typing import Literal

import requests
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .. import config
from ..prompts import CHAT_SYSTEM

router = APIRouter(prefix="/api")


class Message(BaseModel):
    role: Literal["user", "assistant"]   # 브라우저가 system 역할을 끼워 넣지 못하게
    content: str


class ChatIn(BaseModel):
    messages: list[Message]


def error(code: int, msg: str):
    return JSONResponse({"error": msg}, status_code=code)


@router.post("/chat")
def chat(body: ChatIn):
    if not config.OPENAI_API_KEY or not config.OPENAI_MODEL:
        return error(500, ".env 에 OPENAI_API_KEY, OPENAI_MODEL 이 필요해요.")
    msgs = [{"role": m.role, "content": m.content[:4000]} for m in body.messages][-20:]
    if not msgs or msgs[-1]["role"] != "user":
        return error(400, "질문이 비어 있어요.")
    try:
        r = requests.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {config.OPENAI_API_KEY}"},
            json={"model": config.OPENAI_MODEL, "messages": [{"role": "system", "content": CHAT_SYSTEM}] + msgs},
            timeout=90,
        )
    except requests.RequestException as e:
        return error(502, f"OpenAI 연결 실패: {e}")
    if not r.ok:
        try:
            detail = r.json().get("error", {}).get("message", r.reason)
        except ValueError:
            detail = r.reason
        return error(502, f"OpenAI 오류: {detail}")
    return {"reply": r.json()["choices"][0]["message"]["content"]}
