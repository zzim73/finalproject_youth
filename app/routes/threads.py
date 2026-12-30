"""문서 작성 스레드 창구. 화면이 아니라 Spring만 부른다

POST /internal/ai/forms/parse        : 양식 읽기
POST /internal/ai/forms/parse/stream : 양식 읽기 (SSE: step → result)
POST /internal/ai/forms/spots        : 칸마다 HWPX 원본에서 쓸 자리 찾기
POST /internal/ai/questions          : 서술 칸 질문 만들기
POST /internal/ai/drafts             : 초안과 검토, 또는 추가 질문
POST /internal/ai/drafts/stream      : 초안과 검토·채팅 수정 (SSE: step · draft.delta → result)
"""
import hmac
import json
import logging
from collections.abc import Generator, Iterator

from fastapi import APIRouter, Depends, Form, Header, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, TypeAdapter, ValidationError

from .. import config
from ..threads import drafts, forms, spots
from ..threads.extract import FormError
from ..threads.llm import LlmError

log = logging.getLogger(__name__)
SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


def only_spring(x_internal_key: str = Header(default="")) -> None:
    if not config.AI_INTERNAL_KEY or not hmac.compare_digest(x_internal_key.encode(), config.AI_INTERNAL_KEY.encode()):
        raise HTTPException(401)


router = APIRouter(prefix="/internal/ai", dependencies=[Depends(only_spring)])

STATUS = {"UNSUPPORTED_FILE": 415, "INVALID_INPUT": 400}


def _sse(name: str, data: dict) -> str:
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _stream(gen: Generator[tuple[str, dict], None, BaseModel], fail_message: str) -> Iterator[str]:
    """진행 소식(step, draft.delta)을 흘려보내고 마지막에 result나 error로 끝낸다"""
    try:
        while True:
            try:
                name, data = next(gen)
            except StopIteration as done:
                yield _sse("result", done.value.model_dump())
                return
            yield _sse(name, data)
    except FormError as e:
        yield _sse("error", {"code": e.code, "message": e.message})
    except LlmError:
        yield _sse("error", {"code": "AI_FAILED", "message": fail_message})
    except Exception as e:
        # 개인정보가 로그에 남지 않도록 예외 종류만 기록한다
        log.warning("스레드 스트림 실패: %s", type(e).__name__)
        yield _sse("error", {"code": "AI_FAILED", "message": fail_message})


@router.post("/forms/parse")
def parse_forms(files: list[UploadFile]) -> forms.ParsedForm:
    # 파일 개수와 크기는 Spring이 먼저 거른다
    try:
        return forms.parse([(f.filename or "", f.file.read()) for f in files])
    except FormError as e:
        raise HTTPException(STATUS[e.code], {"code": e.code, "message": e.message}) from None
    except LlmError:
        raise HTTPException(502, {"code": "AI_FAILED", "message": "양식을 정리하지 못했어요. 다시 시도해 주세요."}) from None


@router.post("/forms/parse/stream")
def parse_forms_stream(files: list[UploadFile]) -> StreamingResponse:
    # StreamingResponse가 시작되기 전에 UploadFile 바이트를 모두 읽어 둔다
    payload = [(f.filename or "", f.file.read()) for f in files]
    return StreamingResponse(
        _stream(forms.parse_stream(payload), "양식을 정리하지 못했어요. 다시 시도해 주세요."),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )


@router.post("/forms/spots")
def find_spots(files: list[UploadFile], fields: str = Form()) -> spots.SpotResult:
    # 파일 이름은 "1.hwpx"처럼 올린 순서다. fields는 양식 읽기가 돌려준 칸 목록(JSON)이고 적은 값은 받지 않는다
    try:
        given = [(int((f.filename or "").split(".")[0]), f.file.read()) for f in files]
        wanted = TypeAdapter(list[spots.SpotField]).validate_json(fields)
    except (ValueError, ValidationError):
        raise HTTPException(400, {"code": "INVALID_INPUT", "message": "양식을 다시 올려 주세요."}) from None
    try:
        return spots.find(given, wanted)
    except LlmError:
        raise HTTPException(502, {"code": "AI_FAILED", "message": "양식에서 채울 자리를 찾지 못했어요."}) from None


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


@router.post("/drafts/stream")
def make_drafts_stream(body: drafts.DraftRequest) -> StreamingResponse:
    return StreamingResponse(
        _stream(drafts.make_drafts_stream(body), "초안을 쓰지 못했어요. 다시 시도해 주세요."),
        media_type="text/event-stream",
        headers=SSE_HEADERS,
    )
