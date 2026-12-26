"""POST /internal/ai/forms/parse : 문서 작성 스레드 창구. 화면이 아니라 Spring만 부른다"""
import hmac

from fastapi import APIRouter, Depends, Header, HTTPException, UploadFile

from .. import config
from ..threads import forms
from ..threads.extract import FormError
from ..threads.llm import LlmError


def only_spring(x_internal_key: str = Header(default="")) -> None:
    if not config.AI_INTERNAL_KEY or not hmac.compare_digest(x_internal_key.encode(), config.AI_INTERNAL_KEY.encode()):
        raise HTTPException(401)


router = APIRouter(prefix="/internal/ai", dependencies=[Depends(only_spring)])

STATUS = {"UNSUPPORTED_FILE": 415, "INVALID_INPUT": 400}


@router.post("/forms/parse")
def parse_forms(files: list[UploadFile]) -> forms.ParsedForm:
    # 파일 개수와 크기는 Spring이 먼저 거른다
    try:
        return forms.parse([(f.filename or "", f.file.read()) for f in files])
    except FormError as e:
        raise HTTPException(STATUS[e.code], {"code": e.code, "message": e.message}) from None
    except LlmError:
        raise HTTPException(502, {"code": "AI_FAILED", "message": "양식을 정리하지 못했어요. 다시 시도해 주세요."}) from None
