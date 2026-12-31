"""청년몽땅 AI 채팅. 공고를 찾아(app/rag) 답과 출처를 돌려준다

POST /api/chat                : 로그인하지 않은 사람. 화면이 바로 부른다
POST /internal/ai/chat/search : 로그인한 사람의 앞 절반(검색). Spring만 부른다
POST /internal/ai/chat/starters : 첫 화면 질문 후보. Spring이 자격과 관심 분야로 고른다
POST /internal/ai/chat/answer : 뒤 절반(답변). 검색과 답변 사이에 Spring이 찾은 공고의 자격을 판정한다
"""
from datetime import date, datetime
from enum import StrEnum
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from ..rag import find as finder
from ..rag.answer import CITATION, answer
from ..rag.card import Card, card
from ..rag.conditions import used_conditions
from ..rag.llm import LlmError
from ..rag.schemas import Condition, Found, Household, Message, Profile, RagInput, Role, SearchHit, Source, Verdict
from ..rag.search import documents, search
from ..rag.shortlist import shortlist
from ..rag.starters import Starter, starters
from .threads import only_spring

MAX_MESSAGES = 20
MAX_CONTENT = 4000
WARM_UP_QUERY = "청년"
KOREA = ZoneInfo("Asia/Seoul")   # Spring의 자격 판정과 같은 날짜로 나이와 마감을 본다

router = APIRouter(prefix="/api")
internal = APIRouter(prefix="/internal/ai/chat", dependencies=[Depends(only_spring)])


class ChatIn(BaseModel):
    messages: list[Message]


class SearchOut(BaseModel):
    hits: list[SearchHit]
    ask: str | None   # 있으면 공고로 답하지 않고 이 말로 되묻는다


class AnswerIn(ChatIn):
    profile: Profile
    household: Household | None = None
    hits: list[SearchHit]   # search가 준 것을 Spring이 그대로 돌려준다
    verdicts: list[Verdict]
    ask: str | None = None   # search가 준 것. 이 칸을 모르는 옛 Spring이면 찾은 공고로 답한다


class StartersOut(BaseModel):
    starters: list[Starter]


class ThreadType(StrEnum):
    """Spring이 문서 작성 스레드를 열 때 받는 종류. 주택 공고는 제출 서류 칸이 없어 아직 넘기지 않는다"""
    POLICY = "POLICY"


class Preparation(BaseModel):
    """'신청 준비하기'가 문서 작성 화면에 넘기는 값"""
    item_id: str
    thread_type: ThreadType


class CitedSource(BaseModel):
    number: int   # 답 속의 [번호]
    kind: Source   # 화면이 정책, 훈련 같은 이름으로 바꿔 보여 준다
    title: str
    url: str | None
    card: Card   # 금액, 기간, 자격처럼 공고에 적힌 값과 마감 표시
    prepare: Preparation | None   # 신청 서류가 있는 공고에만


class ChatOut(BaseModel):
    reply: str
    sources: list[CitedSource]
    personal: bool   # 비서에서 프로필을 채우면 더 정확해지는 질문
    follow: str | None   # 답 아래에 버튼으로 보여 줄 추가 질문
    conditions: list[Condition] = []   # 바꾸면 결과가 달라질 수 있는 조건. 있을 때만 '다른 조건으로 확인하기'가 나온다. 로그인한 사람에게만
    more: bool   # 맞는 공고가 더 남아 "더 보기"를 보여 준다


class ChatError(HTTPException):
    """Spring에는 detail이 그대로 가고(문서 작성 스레드와 같은 모양), 화면에는 message만 보여 준다"""
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(status, {"code": code, "message": message})
        self.message = message


def warm_up() -> None:
    """서버를 켤 때 모델과 문서를 불러와 첫 질문이 오래 걸리지 않게 한다"""
    search(WARM_UP_QUERY, [], date.today())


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


def find(request: RagInput) -> Found:
    try:
        return finder.find(request)
    except LlmError as e:
        raise ChatError(502, "AI_FAILED", str(e)) from e
    except (OSError, RuntimeError) as e:
        raise ChatError(500, "AI_FAILED", f"공고 검색을 준비하지 못했어요: {e}") from e


def asked(ask: str) -> ChatOut:
    """무엇을 찾는지 되묻는 답. 아직 안내한 공고가 없어 출처와 버튼은 비운다"""
    return ChatOut(reply=ask, sources=[], personal=False, follow=None, more=False)


def reply(request: RagInput, hits: list[SearchHit], verdicts: list[Verdict], changeable: bool = False) -> ChatOut:
    chosen = shortlist(request, hits, verdicts)
    hits = chosen.hits
    try:
        result = answer(request, hits, verdicts, chosen)
    except LlmError as e:
        raise ChatError(502, "AI_FAILED", str(e)) from e
    sources = [CitedSource(
        number=hits.index(h) + 1, kind=h.source, title=h.title, url=h.url, card=card(h, request.today),
        prepare=Preparation(item_id=h.item_ids[0], thread_type=ThreadType.POLICY) if h.has_forms else None,
    ) for h in result.cited]
    return ChatOut(
        reply=result.text, sources=sources, personal=result.personal, more=result.more, follow=result.follow,
        conditions=used_conditions(result.cited, verdicts, chosen.blocked) if changeable and result.judged else [],
    )


@router.post("/chat", response_model=ChatOut)
def chat(body: ChatIn) -> ChatOut | JSONResponse:
    try:
        request = to_input(body, Profile())
        # 누구인지 몰라서 자격 판정 없이 답한다
        found = find(request)
        return asked(found.ask) if found.ask else reply(request, found.hits, verdicts=[])
    except ChatError as e:
        return JSONResponse({"error": e.message}, status_code=e.status_code)


@internal.post("/search")
def search_for_spring(body: ChatIn) -> SearchOut:
    found = find(to_input(body, Profile()))
    return SearchOut(hits=found.hits, ask=found.ask)


@internal.post("/starters")
def starters_for_spring() -> StartersOut:
    try:
        docs = documents()
    except (OSError, RuntimeError) as e:
        raise ChatError(500, "AI_FAILED", f"공고 검색을 준비하지 못했어요: {e}") from e
    return StartersOut(starters=starters(docs, datetime.now(KOREA).date()))


@internal.post("/answer")
def answer_for_spring(body: AnswerIn) -> ChatOut:
    if body.ask:
        return asked(body.ask)
    request = to_input(body, body.profile).model_copy(update={"household": body.household or Household()})
    # household 칸을 안 보내는 옛 Spring은 바꾼 조건도 받지 못한다. 그때는 버튼이 나오지 않게 조건을 비워 둔다
    return reply(request, body.hits, body.verdicts, changeable="household" in body.model_fields_set)
