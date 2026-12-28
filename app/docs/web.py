"""주소 열기: requests로 먼저, 비어 보이면 Playwright(진짜 브라우저)로 다시. robots.txt가 막은 곳은 안 연다"""
import ipaddress
import re
import socket
from functools import lru_cache
from urllib.parse import unquote, urldefrag, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
import urllib3
from bs4 import BeautifulSoup
from playwright.sync_api import Error as BrowserError
from playwright.sync_api import sync_playwright

from .files import read_file

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
HEADERS = {"User-Agent": "Mozilla/5.0"}
MAX_BYTES = 30_000_000
BLANK = 300          # 글이 이보다 짧으면 빈 화면으로 본다
BUTTON = "#받기="     # 주소가 없고 눌러야 받는 파일: "페이지 주소#받기=파일 이름"
FILE = re.compile(r"\.(hwpx?|hml|pdf|docx?|zip)\b", re.I)
FORM = re.compile(r"(신청서|지원서|서식|양식|계획서).{0,12}(다운|받기|내려)")
DOWN = re.compile(r"(파일)?\s*(다운로드|내려받기|다운|받기)")   # 파일 이름은 옆에 따로 적힌 단추
VIEWER = re.compile(r"바로보기|미리보기")   # 파일이 아니라 보기 화면
NAV = re.compile(r"신청|서류|공고|안내|지원|양식|서식|자료|제도|상품|사업")


class Blocked(Exception):
    pass


@lru_cache(2000)
def _public(host: str) -> bool:
    """우리 서버 안쪽 주소(localhost, AWS 내부 등)를 열게 하는 링크를 막는다"""
    # shortcut: 확인한 뒤 주소가 바뀌는 공격은 못 막음, 배포할 때 서버 방화벽으로도 막기
    try:
        found = {a[4][0] for a in socket.getaddrinfo(host, None)}
    except (OSError, UnicodeError):
        return False
    return bool(found) and all(ipaddress.ip_address(ip.split("%")[0]).is_global for ip in found)


def _check_public(url: str) -> None:
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname or not _public(p.hostname):
        raise Blocked


@lru_cache(500)
def _robots(base: str) -> RobotFileParser | None:
    try:
        status, _, _, body = _get(base + "/robots.txt", _check_public, 6)
    except (requests.RequestException, Blocked):
        return None
    text = body.decode("utf-8", "ignore")
    if status != 200 or "user-agent" not in text.lower():
        return None
    rp = RobotFileParser()
    rp.parse(text.splitlines())
    return rp


def _check(url: str) -> None:
    _check_public(url)
    p = urlparse(url)
    rp = _robots(f"{p.scheme}://{p.netloc}")
    if rp and not rp.can_fetch("*", url):
        raise Blocked


def _get(url: str, check, timeout: int = 15):
    """(상태, 마지막 주소, 헤더, 내용). 다른 주소로 넘겨질 때마다 다시 검사한다"""
    with requests.Session() as s:
        s.headers.update(HEADERS)
        for _ in range(6):
            check(url)
            try:
                r = s.get(url, timeout=timeout, stream=True, allow_redirects=False)
            except requests.exceptions.SSLError:   # 인증서를 잘못 설치한 기관이 많다. 공개된 글만 읽고 보내는 정보는 없음
                r = s.get(url, timeout=timeout, stream=True, allow_redirects=False, verify=False)
            with r:
                target = s.get_redirect_target(r)
                if target:
                    url = urljoin(url, target)
                    continue
                body = b""
                for part in r.iter_content(65536):
                    body += part
                    if len(body) > MAX_BYTES:
                        raise requests.RequestException("파일이 너무 큼")
                return r.status_code, url, r.headers, body
    raise requests.TooManyRedirects


def _file_name(url: str, disposition: str) -> str:
    m = re.search(r"filename\*=[^']*''([^;]+)", disposition) or re.search(r'filename="?([^";]+)', disposition)
    name = unquote(m[1] if m else urlparse(url).path.split("/")[-1])
    for code in ("utf-8", "cp949"):   # 헤더의 한글은 깨진 모양으로 온다
        try:
            return name.encode("latin-1").decode(code)
        except UnicodeError:
            continue
    return name


def parse(html, url: str, encoding: str | None = None) -> dict:
    s = BeautifulSoup(html, "html.parser", from_encoding=encoding if isinstance(html, bytes) else None)
    for t in s(["script", "style", "noscript"]):
        t.extract()
    url, links, files = urldefrag(url)[0], {}, {}
    for a in s.find_all(["a", "button"]):
        name, href = " ".join(a.get_text(" ").split())[:70], (a.get("href") or "").strip()
        ext = FILE.search(name)
        if ext:   # "신청서.hwp (다운로드 : 1495회)" → "신청서.hwp"
            name = name[:ext.end()]
        down = DOWN.fullmatch(name)
        if down:
            near = next((t for box in list(a.parents)[:4] if (t := box.find(string=FILE))), None)
            name = " ".join(near.split())[:70] if near else name
        real = href and not href.lower().startswith(("javascript", "#", "mailto", "tel", "data"))
        address = urljoin(url, href) if real else None
        if FILE.search(name + " " + href) or FORM.search(name) or (down and real):
            if (name or real) and not VIEWER.search(name):
                files.setdefault(address or f"{url}{BUTTON}{name}", name or unquote(href.split("/")[-1]))
        elif real and NAV.search(name):
            links.setdefault(address, name)
    direct = {name for u, name in files.items() if BUTTON not in u}
    files = {u: name for u, name in files.items() if BUTTON not in u or name not in direct}
    return {"kind": "글", "text": s.get_text(" ", strip=True), "links": links, "files": files}


def _browser(url: str, button: str | None = None):
    """화면이 다 채워진 뒤 읽는다. button이 있으면 그 파일 단추만 눌러 (이름, 내용)을 받는다"""
    def guard(route):
        try:
            (_check if route.request.is_navigation_request() else _check_public)(route.request.url)
        except Blocked:
            return route.abort()
        route.continue_()

    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context(service_workers="block", accept_downloads=True)
            context.route("**/*", guard)
            page = context.new_page()
            page.goto(url, timeout=20_000, wait_until="domcontentloaded")
            try:
                page.wait_for_load_state("networkidle", timeout=8_000)
            except BrowserError:
                pass   # 계속 움직이는 화면은 지금까지 뜬 것만 읽는다
            frames = [f for f in page.frames if f.url.startswith("http")]
            for f in frames:
                _check(f.url)   # guard는 넘겨진 주소를 못 보므로 읽기 전에 한 번 더
            if button is None:
                out = {"kind": "글", "text": "", "links": {}, "files": {}}
                for f in frames:
                    part = parse(f.content(), f.url)
                    out["text"] += part["text"] + " "
                    out["links"] |= part["links"]
                    out["files"] |= part["files"]
                return out
            for f in frames:
                items = f.locator("a, button")
                names = items.evaluate_all("els => els.map(e => e.textContent.replace(/\\s/g, ''))")
                want = re.sub(r"\s", "", button)
                spot = next((i for i, n in enumerate(names) if n.startswith(want)), None)
                if spot is not None:
                    with page.expect_download(timeout=20_000) as d:
                        items.nth(spot).click(timeout=5_000)
                    _check_public(d.value.url)
                    path = d.value.path()
                    if path.stat().st_size > MAX_BYTES:
                        return None
                    return d.value.suggested_filename, path.read_bytes()
        finally:
            browser.close()
    return None


def open_page(url: str) -> dict:
    """kind: 글, 빈화면, 파일, 접근금지, 접속실패"""
    try:
        if BUTTON in url:
            page, name = url.split(BUTTON, 1)
            # 신청·제출 단추를 누르는 일이 없도록 파일 이름으로 보이는 것만
            if not (FILE.search(name) or FORM.search(name)):
                return {"kind": "접근금지"}
            _check(page)
            got = _browser(page, name)
            return {"kind": "파일", "name": got[0], "text": read_file(got[1])} if got else {"kind": "접속실패"}
        status, final, headers, body = _get(url, _check)
    except Blocked:
        return {"kind": "접근금지"}
    except (requests.RequestException, BrowserError, ValueError):
        return {"kind": "접속실패"}
    if status != 200:
        return {"kind": "접속실패"}
    kind = headers.get("content-type", "").lower()
    disposition = headers.get("content-disposition", "")
    if "attachment" in disposition.lower() or not ("html" in kind or body.lstrip()[:1] == b"<"):
        return {"kind": "파일", "name": _file_name(final, disposition), "text": read_file(body)}
    charset = re.search(r"charset=([\w-]+)", kind)
    page = parse(body, final, charset[1] if charset else None)
    if len(page["text"]) < BLANK and not page["files"]:
        try:
            page = _browser(final)
        except Blocked:
            return {"kind": "접근금지"}
        except BrowserError:
            pass
        if len(page["text"]) < BLANK and not page["files"]:
            page["kind"] = "빈화면"
    return page
