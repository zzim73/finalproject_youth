"""답을 만드는 동안의 소식을 SSE로 보내고, 연결이 끊긴 화면이 다시 받아 갈 수 있게 마지막 소식을 잠깐 보관한다

step   : {"step": "search"}           지금 하는 일 (app/rag/schemas.py의 Step)
result : 답과 공고 카드 (ChatOut)     답을 검증한 뒤라야 보여 줄 공고가 정해져서 한 번에 보낸다
error  : {"code": ..., "message": ...}
"""
import logging
import threading
from collections.abc import Callable, Iterator
from enum import StrEnum
from queue import Queue

from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, JsonValue

from ..rag.schemas import Report, Step
from .threads import SSE_HEADERS, _sse

log = logging.getLogger("uvicorn.error")
KEEP_SECONDS = 600   # 동의서(frontend/ai/index.html)와 화면(chat.js)에 적은 10분과 같은 값


class Event(StrEnum):
    STEP = "step"
    RESULT = "result"
    ERROR = "error"


class News(BaseModel):
    event: Event
    data: dict[str, JsonValue]


# shortcut: 서버 한 대의 메모리에만 둔다. 서버를 다시 켜면 사라지고, 여러 대로 늘리면 DB나 Redis로 옮길 것
_kept: dict[str, News] = {}


def kept(key: str) -> News | None:
    return _kept.get(key)


def _keep(key: str | None, news: News) -> None:
    if key is None:
        return
    if key not in _kept:
        # 개인정보가 섞인 답일 수 있어, 아무도 찾지 않아도 시간이 되면 지운다
        timer = threading.Timer(KEEP_SECONDS, _kept.pop, (key, None))
        timer.daemon = True
        timer.start()
    _kept[key] = news


def stream(work: Callable[[Report], BaseModel], key: str | None, keep_result: bool = True) -> StreamingResponse:
    """work를 따로 돌려서, 화면이 먼저 닫혀도 답을 끝까지 만들어 보관한다"""
    queue: Queue[News] = Queue()

    def tell(news: News) -> None:
        if keep_result or news.event is not Event.RESULT:
            _keep(key, news)
        queue.put(news)

    def run() -> None:
        try:
            tell(News(event=Event.RESULT, data=work(lambda step: tell(News(event=Event.STEP, data={"step": step}))).model_dump(mode="json")))
        except HTTPException as e:
            tell(News(event=Event.ERROR, data=e.detail))
        except Exception as e:
            # 종류를 가리지 않는 이유: 소식 없이 끝나면 화면이 계속 기다린다. 내용에는 개인정보가 섞일 수 있어 종류만 남긴다
            log.error("채팅 답변 실패: %s", type(e).__name__)
            tell(News(event=Event.ERROR, data={"code": "AI_FAILED", "message": "답변을 만들지 못했어요."}))

    def events() -> Iterator[str]:
        while True:
            news = queue.get()
            yield _sse(news.event, news.data)
            if news.event is not Event.STEP:
                return

    threading.Thread(target=run, daemon=True).start()
    return StreamingResponse(events(), media_type="text/event-stream", headers=SSE_HEADERS)
