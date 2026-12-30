"""청년몽땅 AI 서버
실행: .venv/bin/uvicorn app.main:app --port 8000   →   http://localhost:8000 (채팅: /ai/)

- /api/*   : AI 기능 (routes/)
- /internal/ai/* : Spring만 부르는 AI 기능
- /ai/     : 채팅 화면 (frontend/ai, 직접 만드는 화면)
- /        : 원본 사이트 복제 (site/, crawler/build_site.py 가 생성)
- *.do     : 로컬에 없는 원본 API는 원본으로 전달
"""
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response
from starlette.types import Scope

from .config import FRONTEND, SITE
from .routes import assistant, chat, proxy, threads

log = logging.getLogger("uvicorn.error")


class FreshFiles(StaticFiles):
    """이 지시가 없으면 브라우저가 예전 chat.js를 묻지 않고 계속 써서 고친 화면이 보이지 않는다. 바뀌지 않았으면 304라 다시 받지 않는다"""
    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    try:
        chat.warm_up()
    except (OSError, RuntimeError) as e:
        # DB에 연결되지 않아도 사이트와 비서는 쓸 수 있게, 서버는 켜고 채팅만 오류로 답한다
        log.error("채팅 검색을 준비하지 못했어요: %s", e)
    yield


app = FastAPI(title="청년몽땅 AI", lifespan=lifespan)
app.include_router(chat.router)
app.include_router(chat.internal)
app.include_router(assistant.router)
app.include_router(threads.router)
app.include_router(proxy.router)
# 마운트는 등록 순서대로 매칭되니 /ai 를 / 보다 먼저
app.mount("/ai", FreshFiles(directory=FRONTEND / "ai", html=True), name="ai")
if SITE.is_dir():
    app.mount("/", StaticFiles(directory=SITE, html=True), name="site")
else:
    # site/는 git에 없어 따로 만들어야 한다. 없어도 채팅은 켜지게 한다
    log.warning("site/ 폴더가 없어 원본 사이트 화면은 빼고 켜요. 만드는 방법: README의 실행")
