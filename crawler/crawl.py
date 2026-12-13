"""청년 몽땅 정보통(youth.seoul.go.kr) 공개 화면 수집기.

사용: .venv/bin/python crawler/crawl.py [source ...]   (생략 시 전체, SOURCES 순서대로)
결과: data/<source>.jsonl (상세 1건 = 1줄), data/<source>.csv
중단 후 다시 실행하면 이미 받은 id는 건너뛴다. 요청 사이 1초 대기.
"""
import csv, json, re, sys, time
from pathlib import Path
import requests
from bs4 import BeautifulSoup

BASE = "https://youth.seoul.go.kr"
DATA = Path(__file__).resolve().parent.parent / "data"
DELAY = 1.0
ID = r"goView\('?(\d+)'?\)"

# name: (목록 URL(page), 상세 URL(id), 목록 1페이지 건수 상한 추정용 아님 - 빈 페이지 나오면 중단)
SOURCES = {
    "seoul_policy":   ("/infoData/plcyInfo/ctList.do?key=2309150002&tabKind=002&pageIndex={p}",
                       "/infoData/plcyInfo/view.do?key=2309150002&plcyBizId={id}&tabKind=001"),
    "gu_policy":      ("/infoData/plcyInfo/guList.do?key=2309150002&tabKind=003&pageIndex={p}",
                       "/infoData/plcyInfo/view.do?key=2309150002&plcyBizId={id}&tabKind=001"),
    "notice":         ("/bbs/list.do?key=2303300002&sc_bbsCtgrySn=2304110001&pageIndex={p}",
                       "/bbs/view.do?key=2303300002&pstSn={id}&sc_bbsCtgrySn=2304110001"),
    "research":       ("/infoData/grpData/list.do?key=2309230001&pageIndex={p}",
                       "/infoData/grpData/view.do?key=2309230001&infoDataStngId={id}"),
    "space":          ("/infoData/spacInfo/list.do?key=2309200006&pageIndex={p}",
                       "/infoData/spacInfo/view.do?key=2309200006&infoDataStngId={id}"),
    "central_policy": ("/infoData/youthPlcyInfo/list1.do?key=2309160001&tabKind=002&pageIndex={p}",
                       "/infoData/youthPlcyInfo/view.do?key=2309160001&plcyBizId={id}"),
    "support_info":   ("/infoData/sprtInfo/list.do?key=2309130006&pageIndex={p}&recordCountPerPage=100",
                       "/infoData/sprtInfo/view.do?key=2309130006&sprtInfoId={id}"),
}
# 한 번만 받는 고정 안내 페이지
CONTENT_PAGES = {
    "청년정책 사용설명": "/content.do?key=2311130002",
    "고민타파 RG": "/youthContsRg.do?key=2311130003",
    "청년행복 프로젝트": "/content.do?key=2310100006",
    "청년기본법": "/content.do?key=2310100008",
    "서울시 청년 관련 조례": "/content.do?key=2310100009",
    "청년몽땅 AI(현재 화면)": "/ai/smart/api/smartUI/main.do",
}
# 최신순 상위 N건만 수집 (타지역 정책은 서울 기준이라, 정책후기는 AI 비서 기능에 불필요해 제외)
LIMITS = {"support_info": 1000}
DROP_FIELDS = {"이름", "작성자"}  # 개인 식별 정보는 저장하지 않음

S = requests.Session()
S.headers["User-Agent"] = "Mozilla/5.0 (educational project crawler)"


def get(path):
    for attempt in range(5):
        try:
            r = S.get(BASE + path, timeout=30)
            time.sleep(DELAY)
            # 대기열 화면 등 본문 없는 응답이면 쉬었다 재시도
            if r.status_code == 200 and ('name="frm"' in r.text or "printId" in r.text):
                return r.text
        except requests.RequestException:
            pass
        time.sleep(10 * (attempt + 1))
    raise RuntimeError("fetch failed: " + path)


def clean(t):
    return re.sub(r"[ \t ]+", " ", re.sub(r"\n\s*\n+", "\n", t)).strip()


def abs_url(u):
    return BASE + u if u.startswith("/") else u


def block_text(el):
    """인라인 태그는 붙이고, 문단·줄바꿈 단위로만 개행"""
    el = BeautifulSoup(str(el), "lxml")
    for br in el.find_all("br"):
        br.replace_with("\n")
    for b in el.find_all(["p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "section"]):
        b.append("\n")
    return clean(el.get_text(""))


def main_area(html):
    s = BeautifulSoup(html, "lxml")
    f = s.find("form", attrs={"name": "frm"}) or s.find(id="printId") or s.body
    for t in f(["script", "style", "input", "caption", "colgroup", "textarea"]):
        t.decompose()
    return f


def list_page(html):
    """목록 1페이지 -> [(id, 목록에 보이는 메타)]"""
    f = main_area(html)
    out = []
    for a in f.find_all(attrs={"onclick": re.compile(ID)}):
        m = re.search(ID, a["onclick"])
        item = a.find_parent(["li", "tr"]) or a.find_parent(class_="feed-item") or a.parent
        meta = {}
        for el in item.find_all(class_=True):
            k = "_".join(el["class"])
            v = clean(el.get_text(" ", strip=True))
            if v and k not in meta:
                meta[k] = v
        for td in item.find_all("td", attrs={"data-cell-header": True}):
            if td["data-cell-header"] not in DROP_FIELDS:
                meta[td["data-cell-header"]] = clean(td.get_text(" ", strip=True))
        out.append((m.group(1), meta))
    return out


def detail(html):
    f = main_area(html)
    d = {}
    title = f.select_one(".policy-detail .title, .feed-view .tit strong, .view-header h4")
    if title:
        d["제목"] = clean(title.get_text(" "))
    cate = f.select_one(".feed-view .cate, .view-header .tit strong.fc-blue")
    if cate:
        d["분류"] = clean(cate.get_text(" "))
    # 표(th/td): 섹션명(사업개요/신청자격/...)을 앞에 붙임
    for table in f.find_all("table"):
        sec_el = table.find_previous_sibling("strong")
        sec = clean(sec_el.get_text()) + "." if sec_el else ""
        for th in table.find_all("th"):
            td = th.find_next_sibling("td")
            if td:
                d[sec + clean(th.get_text(" "))] = block_text(td)
    # 정보 목록(<li><em>라벨</em>값</li>, <li><i>라벨</i>값</li>)
    for li in f.select(".info li, ul.tag li"):
        lab = li.find(["em", "i"])
        if lab:
            k = re.sub(r"\s+", "", lab.get_text())
            lab.extract()
            if k and k not in DROP_FIELDS:
                d[k] = clean(li.get_text(" "))
        elif li.parent.get("class") == ["tag"]:
            d.setdefault("태그", []).append(clean(li.get_text()))
    body = f.select_one(".editor-text, .view-cont .txt")
    if body:
        for el in body.find_all(src=True):
            el["src"] = abs_url(el["src"])
        for el in body.find_all(href=True):
            el["href"] = abs_url(el["href"])
        d["본문_html"] = body.decode_contents().strip()
        d["본문"] = block_text(body)
    links = [a["href"] for a in f.select(".btn-group a[href^=http], td a[href^=http]")]
    if links:
        d["링크"] = links
    files = [clean(a.get_text()) for a in f.select("a[href*='fileDown']")]
    if files:
        d["첨부파일"] = files
    return d


def crawl(name):
    list_tpl, view_tpl = SOURCES[name]
    (DATA / "cache").mkdir(parents=True, exist_ok=True)
    out = DATA / f"{name}.jsonl"
    done = set()
    if out.exists():
        done = {json.loads(l)["id"] for l in out.open()}
    ids_file = DATA / "cache" / f"{name}_list.json"
    if ids_file.exists():
        items = json.loads(ids_file.read_text())
    else:
        items, seen, p = {}, set(), 1
        while True:
            page = list_page(get(list_tpl.format(p=p)))
            new = [(i, m) for i, m in page if i not in seen]
            if not new:
                break
            for i, m in new:
                seen.add(i)
                items[i] = m
            print(f"[{name}] list p{p}: total {len(items)}", flush=True)
            if len(items) >= LIMITS.get(name, 10**9):
                items = dict(list(items.items())[:LIMITS[name]])
                break
            p += 1
        ids_file.write_text(json.dumps(items, ensure_ascii=False))
    todo = [i for i in items if i not in done]
    print(f"[{name}] {len(items)} items, {len(todo)} to fetch", flush=True)
    with out.open("a") as fo:
        for n, i in enumerate(todo, 1):
            try:
                rec = {"id": i, "url": BASE + view_tpl.format(id=i), "목록": items[i], **detail(get(view_tpl.format(id=i)))}
            except RuntimeError as e:
                print(e, flush=True)
                continue
            fo.write(json.dumps(rec, ensure_ascii=False) + "\n")
            fo.flush()
            if n % 50 == 0:
                print(f"[{name}] {n}/{len(todo)}", flush=True)
    to_csv(name)


def to_csv(name):
    rows = [json.loads(l) for l in (DATA / f"{name}.jsonl").open()]
    cols = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    with (DATA / f"{name}.csv").open("w", newline="", encoding="utf-8-sig") as fo:
        w = csv.DictWriter(fo, cols)
        w.writeheader()
        for r in rows:
            w.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v for k, v in r.items()})
    print(f"[{name}] csv {len(rows)} rows", flush=True)


def crawl_content():
    out = DATA / "content_pages.json"
    if out.exists():
        return
    (DATA / "cache").mkdir(parents=True, exist_ok=True)
    res = {}
    for k, path in CONTENT_PAGES.items():
        html = get(path) if "ai/" not in path else S.get(BASE + path, timeout=30).text
        s = BeautifulSoup(html, "lxml")
        for t in s(["script", "style"]):
            t.decompose()
        main = s.find(id="printId") or s.body
        res[k] = {"url": BASE + path, "본문": clean(main.get_text("\n"))}
        if "ai/" in path:
            (DATA / "evidence_ai_page.html").write_text(html)
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print("[content] saved", len(res), flush=True)


if __name__ == "__main__":
    names = sys.argv[1:] or ["content"] + list(SOURCES)
    for n in names:
        crawl_content() if n == "content" else crawl(n)
