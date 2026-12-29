"""문서 작성 스레드 창구. 화면이 아니라 Spring만 부른다

POST /internal/ai/forms/parse : 양식 읽기
POST /internal/ai/questions   : 서술 칸 질문 만들기
POST /internal/ai/drafts      : 초안과 검토, 또는 추가 질문
"""
import hmac

from fastapi import APIRouter, Depends, Header, HTTPException, UploadFile

from .. import config
from ..threads import drafts, forms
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


@router.post("/questions")
def make_questions(body: drafts.QuestionRequest) -> drafts.QuestionResult:
    try:
        return drafts.make_questions(body)
    except LlmError:
        raise HTTPException(502, {"code": "AI_FAILED", "message": "질문을 만들지 못했어요. 다시 시도해 주세요."}) from None


@router.post("/drafts")
def make_drafts(body: drafts.DraftRequest) -> drafts.DraftResult:
    try:
        return drafts.make_drafts(body)
    except LlmError:
        raise HTTPException(502, {"code": "AI_FAILED", "message": "초안을 쓰지 못했어요. 다시 시도해 주세요."}) from None
