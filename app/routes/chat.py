"""청년몽땅 AI 채팅. 공고를 찾아(app/rag) 답과 출처를 돌려준다

POST /api/chat                : 로그인하지 않은 사람. 화면이 바로 부른다
POST /internal/ai/chat/search : 로그인한 사람의 앞 절반(검색). Spring만 부른다
POST /internal/ai/chat/answer : 뒤 절반(답변). 검색과 답변 사이에 Spring이 찾은 공고의 자격을 판정한다
"""
import threading
from datetime import date, datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from ..rag.answer import CITATION, answer
from ..rag.llm import LlmError
from ..rag.route import choose_sources
from ..rag.schemas import ChoiceResult, Message, Profile, RagInput, Role, SearchHit, SourceGroup, Verdict
from ..rag.search import search
from ..rag.understand import understand
from .threads import only_spring

MAX_MESSAGES = 20
MAX_CONTENT = 4000
WARM_UP_QUERY = "청년"
KOREA = ZoneInfo("Asia/Seoul")   # Spring의 자격 판정과 같은 날짜로 나이와 마감을 본다

router = APIRouter(prefix="/api")
internal = APIRouter(prefix="/internal/ai/chat", dependencies=[Depends(only_spring)])
# 동시에 온 요청이 임베딩 모델을 두 번 불러오거나, 한 모델을 같이 쓰다 오류가 나지 않게 검색은 한 번에 하나씩
_search_lock = threading.Lock()


class ChatIn(BaseModel):
    messages: list[Message]


class SearchOut(BaseModel):
    hits: list[SearchHit]


class AnswerIn(ChatIn):
    profile: Profile
    hits: list[SearchHit]   # search가 준 것을 Spring이 그대로 돌려준다
    verdicts: list[Verdict]


class CitedSource(BaseModel):
    number: int   # 답 속의 [번호]
    title: str
    url: str | None


class ChatOut(BaseModel):
    reply: str
    sources: list[CitedSource]
    personal: bool   # 비서에서 프로필을 채우면 더 정확해지는 질문


class ChatError(HTTPException):
    """Spring에는 detail이 그대로 가고(문서 작성 스레드와 같은 모양), 화면에는 message만 보여 준다"""
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(status, {"code": code, "message": message})
        self.message = message


def locked_search(query: str, groups: list[SourceGroup], today: date) -> list[SearchHit]:
    with _search_lock:
        return search(query, groups, today)


def warm_up() -> None:
    """서버를 켤 때 모델과 문서를 불러와 첫 질문이 오래 걸리지 않게 한다"""
    locked_search(WARM_UP_QUERY, [], date.today())


def to_history(message: Message) -> Message:
    # 앞 답의 [번호]는 그때 찾은 문서의 번호라, 남겨 두면 이번 문서의 번호와 섞인다
    text = CITATION.sub("", message.content) if message.role is Role.ASSISTANT else message.content
    return Message(role=message.role, content=text[:MAX_CONTENT])


def to_input(body: ChatIn, profile: Profile) -> RagInput:
    messages = body.messages[-MAX_MESSAGES:]
    if not messages or messages[-1].role is not Role.USER or not messages[-1].content.strip():
        raise ChatError(400, "INVALID_INPUT", "질문이 비어 있어요.")
    return RagInput(
        question=messages[-1].content[:MAX_CONTENT], history=[to_history(m) for m in messages[:-1]],
        profile=profile, today=datetime.now(KOREA).date(),
    )


def find(request: RagInput) -> list[SearchHit]:
    try:
        query = understand(request.question, request.history)
        choice = choose_sources(query.text)
        # run.py와 같은 규칙: 혜택과 무관한 말에는 문서를 붙이지 않는다
        return [] if choice.result is ChoiceResult.NONE else locked_search(query.text, choice.groups, request.today)
    except LlmError as e:
        raise ChatError(502, "AI_FAILED", str(e)) from e
    except (OSError, RuntimeError) as e:
        raise ChatError(500, "AI_FAILED", f"공고 검색을 준비하지 못했어요: {e}") from e


def reply(request: RagInput, hits: list[SearchHit], verdicts: list[Verdict]) -> ChatOut:
    try:
        result = answer(request, hits, verdicts)
    except LlmError as e:
        raise ChatError(502, "AI_FAILED", str(e)) from e
    sources = [CitedSource(number=hits.index(h) + 1, title=h.title, url=h.url) for h in result.cited]
    return ChatOut(reply=result.text, sources=sources, personal=result.personal)


@router.post("/chat", response_model=ChatOut)
def chat(body: ChatIn) -> ChatOut | JSONResponse:
    try:
        request = to_input(body, Profile())
        # 누구인지 몰라서 자격 판정 없이 답한다
        return reply(request, find(request), verdicts=[])
    except ChatError as e:
        return JSONResponse({"error": e.message}, status_code=e.status_code)


@internal.post("/search")
def search_for_spring(body: ChatIn) -> SearchOut:
    return SearchOut(hits=find(to_input(body, Profile())))


@internal.post("/answer")
def answer_for_spring(body: AnswerIn) -> ChatOut:
    return reply(to_input(body, body.profile), body.hits, body.verdicts)
