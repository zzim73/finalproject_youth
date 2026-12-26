"""청년몽땅 AI 서버
실행: .venv/bin/uvicorn app.main:app --port 8000   →   http://localhost:8000 (채팅: /ai/)

- /api/*   : AI 기능 (routes/)
- /internal/ai/* : Spring만 부르는 AI 기능
- /ai/     : 채팅 화면 (frontend/ai, 직접 만드는 화면)
- /        : 원본 사이트 복제 (site/, crawler/build_site.py 가 생성)
- *.do     : 로컬에 없는 원본 API는 원본으로 전달
"""
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .config import FRONTEND, SITE
from .routes import assistant, chat, proxy, threads

app = FastAPI(title="청년몽땅 AI")
app.include_router(chat.router)
app.include_router(assistant.router)
app.include_router(threads.router)
app.include_router(proxy.router)
# 마운트는 등록 순서대로 매칭되니 /ai 를 / 보다 먼저
app.mount("/ai", StaticFiles(directory=FRONTEND / "ai", html=True), name="ai")
app.mount("/", StaticFiles(directory=SITE, html=True), name="site")
