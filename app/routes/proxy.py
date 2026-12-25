"""로컬에 없는 원본 사이트 API(*.do: 메인 슬라이더·캘린더 등)를 원본 서버로 전달"""
import requests
from fastapi import APIRouter, Request, Response
from fastapi.responses import RedirectResponse

from ..config import ORIGIN

router = APIRouter()


@router.get("/userSeoulLogin.do", include_in_schema=False)
def login():
    """목업의 로그인 버튼 → 우리 로그인 화면 (아래 proxy보다 먼저 있어야 함)"""
    # shortcut: 내 컴퓨터의 Spring 주소, 배포하면 바꿈
    return RedirectResponse("http://localhost:8080/login.html", 302)


@router.api_route("/{path:path}.do", methods=["GET", "POST"], include_in_schema=False)
async def proxy(path: str, request: Request):
    body = await request.body()
    url = f"{ORIGIN}/{path}.do" + (f"?{request.url.query}" if request.url.query else "")
    try:
        r = requests.request(request.method, url, data=body or None, timeout=20, headers={
            "User-Agent": "Mozilla/5.0 (educational project)",
            "Content-Type": request.headers.get("content-type", "application/x-www-form-urlencoded"),
            "X-Requested-With": "XMLHttpRequest"})
    except requests.RequestException as e:  # 원본 실패는 로컬 화면을 깨지 않게 502로만 응답
        return Response(str(e), status_code=502, media_type="text/plain")
    return Response(r.content, status_code=r.status_code, media_type=r.headers.get("Content-Type", "text/html"))
