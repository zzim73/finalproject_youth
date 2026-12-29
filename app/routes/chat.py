"""POST /api/chat : 청년몽땅 AI 채팅. 공고를 찾아(app/rag) 답과 출처를 돌려준다"""
import threading
from datetime import date

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from ..rag.answer import CITATION, answer
from ..rag.llm import LlmError
from ..rag.route import choose_sources
from ..rag.schemas import ChoiceResult, Message, RagInput, Role, SearchHit, SourceGroup
from ..rag.search import search
from ..rag.understand import understand

MAX_MESSAGES = 20
MAX_CONTENT = 4000
WARM_UP_QUERY = "청년"

router = APIRouter(prefix="/api")
# 동시에 온 요청이 임베딩 모델을 두 번 불러오거나, 한 모델을 같이 쓰다 오류가 나지 않게 검색은 한 번에 하나씩
_search_lock = threading.Lock()


class ChatIn(BaseModel):
    messages: list[Message]


class CitedSource(BaseModel):
    number: int   # 답 속의 [번호]
    title: str
    url: str | None


class ChatOut(BaseModel):
    reply: str
    sources: list[CitedSource]


def error(code: int, msg: str) -> JSONResponse:
    return JSONResponse({"error": msg}, status_code=code)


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


@router.post("/chat", response_model=ChatOut)
def chat(body: ChatIn) -> ChatOut | JSONResponse:
    messages = body.messages[-MAX_MESSAGES:]
    if not messages or messages[-1].role is not Role.USER or not messages[-1].content.strip():
        return error(400, "질문이 비어 있어요.")
    request = RagInput(
        question=messages[-1].content[:MAX_CONTENT], history=[to_history(m) for m in messages[:-1]], today=date.today(),
    )
    try:
        query = understand(request.question, request.history)
        choice = choose_sources(query.text)
        # run.py와 같은 규칙: 혜택과 무관한 말에는 문서를 붙이지 않는다
        hits = [] if choice.result is ChoiceResult.NONE else locked_search(query.text, choice.groups, request.today)
        # Spring 자격 판정이 들어올 자리. 아직 없어서 비워 둔다
        result = answer(request, hits, verdicts=[])
    except LlmError as e:
        return error(502, str(e))
    except (OSError, RuntimeError) as e:
        return error(500, f"공고 검색을 준비하지 못했어요: {e}")
    sources = [CitedSource(number=hits.index(h) + 1, title=h.title, url=h.url) for h in result.cited]
    return ChatOut(reply=result.text, sources=sources)
