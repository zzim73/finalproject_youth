"""원본 화면 템플릿(HTML)은 crawler/templates/, 정적 자산(/resource/ 아래 CSS·JS·이미지·폰트)은 site/ 로 복사.
사용: .venv/bin/python crawler/mirror.py
"""
import re, time
from pathlib import Path
from urllib.parse import urljoin
import requests

BASE = "https://youth.seoul.go.kr"
ROOT = Path(__file__).resolve().parent.parent
WEB, TPL = ROOT / "site", ROOT / "crawler" / "templates"
TEMPLATES = {
    "main": "/mainA.do",
    "policy_list": "/infoData/plcyInfo/ctList.do?key=2309150002&tabKind=002&pageIndex=1",
    "policy_view": "/infoData/plcyInfo/view.do?key=2309150002&plcyBizId=20261023005400214281&tabKind=001",
    "central_list": "/infoData/youthPlcyInfo/list1.do?key=2309160001&tabKind=002&pageIndex=1",
    "support_list": "/infoData/sprtInfo/list.do?key=2309130006",
    "support_view": "/infoData/sprtInfo/view.do?key=2309130006&sprtInfoId=76414",
    "notice_list": "/bbs/list.do?key=2303300002&sc_bbsCtgrySn=2304110001",
    "notice_view": "/bbs/view.do?key=2303300002&pstSn=2612010003&sc_bbsCtgrySn=2304110001",
}
S = requests.Session()
S.headers["User-Agent"] = "Mozilla/5.0 (educational project)"
got = set()


def fetch(path):
    time.sleep(0.5)
    r = S.get(BASE + path, timeout=30)
    r.raise_for_status()
    return r


def asset(path):
    path = path.split("#")[0].split("?")[0]
    if not path.startswith("/resource/") or path in got or "blueworksAgent" in path:
        return
    got.add(path)
    try:
        r = fetch(path)
    except requests.RequestException as e:
        print("skip", path, e)
        return
    out = WEB / path.lstrip("/")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(r.content)
    if path.endswith(".css"):  # CSS 안의 url(...) 도 따라감
        for u in re.findall(r"url\(\s*['\"]?([^'\")]+)", r.text):
            if not u.startswith("data:"):
                asset(urljoin(path, u))


def main():
    TPL.mkdir(parents=True, exist_ok=True)
    for name, path in TEMPLATES.items():
        html = fetch(path).text
        (TPL / f"{name}.html").write_text(html)
        for u in re.findall(r"""(?:src|href)=["'](/resource/[^"'\s]+)""", html):
            asset(u)
        for u in re.findall(r"url\(\s*['\"]?(/resource/[^'\")]+)", html):
            asset(u)
        print(name, "ok, assets:", len(got), flush=True)


if __name__ == "__main__":
    main()
