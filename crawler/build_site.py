"""원본 화면(crawler/templates)을 그대로 두고 목록·상세 내용만 수집 데이터(data/)로 바꿔 site/ 에 정적 페이지를 만든다.
사용: .venv/bin/python crawler/build_site.py   (보기: 서버 실행 후 http://localhost:8000)
수집이 덜 끝나도 돌릴 수 있다. 상세를 아직 못 받은 항목은 원본 사이트로 연결한다.
"""
import copy, json, re
from pathlib import Path
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
DATA, WEB, TPL = ROOT / "data", ROOT / "site", ROOT / "crawler" / "templates"
ORIGIN = "https://youth.seoul.go.kr"

# 섹션: (템플릿 목록, 템플릿 상세, 데이터 이름, 한 페이지 건수)
SECTIONS = {
    "policy":  ("policy_list", "policy_view", "seoul_policy", 5),
    "gu":      ("policy_list", "policy_view", "gu_policy", 5),
    "central": ("central_list", "policy_view", "central_policy", 5),
    "support": ("support_list", "support_view", "support_info", 8),
    "notice":  ("notice_list", "notice_view", "notice", 10),
}
# 원본 주소 → 로컬 페이지
ROUTES = [
    (r"^/mainA?\.do", "/index.html"),
    (r"^/userSeoulLogin\.do", "/userSeoulLogin.do"),  # 서버(app/routes/proxy.py)가 우리 로그인 화면으로 보냄
    (r"^/infoData/plcyInfo/(list|ctList)\.do", "/policy/list_1.html"),
    (r"^/infoData/plcyInfo/guList\.do", "/gu/list_1.html"),
    (r"^/infoData/youthPlcyInfo/(list|list1)\.do", "/central/list_1.html"),
    (r"^/infoData/sprtInfo/view\.do.*sprtInfoId=(\d+)", "/support/view/{1}.html"),
    (r"^/infoData/sprtInfo/list\.do", "/support/list_1.html"),
    (r"^/bbs/view\.do\?key=2303300002.*pstSn=(\d+)", "/notice/view/{1}.html"),
    (r"^/bbs/list\.do\?key=2303300002", "/notice/list_1.html"),
]
# 대기열(webgate) 스크립트만 제거. 행동로그(_bwa) 스크립트는 슬라이더 초기화 코드와 섞여 있어 유지
BLOCK = re.compile(r"webgate|devy\.kr|seoulyouth\.kr", re.I)
BLOCK_SRC = re.compile(r"blueworks", re.I)


def load(name):
    lst = DATA / "cache" / f"{name}_list.json"
    items = json.loads(lst.read_text()) if lst.exists() else {}
    det = DATA / f"{name}.jsonl"
    details = {}
    if det.exists():
        for l in det.open():
            r = json.loads(l)
            details[r["id"]] = r
    return items, details


def local(href):
    if not href or not href.startswith("/") or href.startswith("/resource/"):
        return href
    for pat, to in ROUTES:
        m = re.search(pat, href)
        if m:
            out = to.replace("{1}", m.group(1) if m.groups() else "")
            if "/view/" not in out or (WEB / out.lstrip("/")).exists():
                return out
    return ORIGIN + href


def page(tpl):
    s = BeautifulSoup((TPL / f"{tpl}.html").read_text(), "lxml")
    # 로컬에는 원본 서버 API(통계·추천 등)가 없어 실패 시 뜨는 alert 를 콘솔로 돌림
    stub = s.new_tag("script")
    stub.string = "window.alert=function(m){console.warn('[local] alert:',m)};"
    s.head.insert(0, stub)
    for t in s.find_all("script"):
        if BLOCK.search(t.get("src", "") + (t.string or "")) or BLOCK_SRC.search(t.get("src", "")):
            t.decompose()
    return s


def finish(s, out):
    """링크 정리 후 저장 (상세 페이지가 다 만들어진 뒤 호출)"""
    for a in s.find_all(["a", "link", "img", "script", "form"]):
        for attr in ("href", "src", "action"):
            v = a.get(attr)
            if v and "/ai/smart/api/smartUI/main.do" in v:  # 퀵메뉴 '청년몽땅 AI' → 새 채팅 화면
                a[attr] = "/ai/index.html"
                a.attrs.pop("target", None); a.attrs.pop("title", None)  # 현재 창에서 이동
            elif v and v.startswith("//"):  # 로컬(http)에서 서울시 공통 GNB가 http로 요청돼 실패하는 것 방지
                a[attr] = "https:" + v
            elif v and v.startswith("/") and not v.startswith("/resource/"):
                a[attr] = local(v)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(str(s))


def go(el, url):
    el["href"] = url
    el["onclick"] = f"location.href='{url}'; return false;"


def view_url(sec, i, details, rec):
    return f"/{sec}/view/{i}.html" if i in details else rec


def set_text(el, text):
    if el is not None:
        el.string = text or ""


def paging(s, sec, p, last):
    pg = s.select_one(".pagination")
    if not pg:
        return
    proto = pg.find("a", class_="page") or pg.find("a", class_="on")
    first, prev, nxt, lst = (pg.select_one(c) for c in (".first", ".prev", ".next", ".last"))
    for a in pg.find_all("a"):
        if a not in (first, prev, nxt, lst):
            a.extract()
    start = (p - 1) // 5 * 5 + 1
    for n in range(start, min(start + 4, last) + 1):
        a = copy.copy(proto)
        a.string = str(n)
        if n == p:
            a.attrs = {"href": "#none", "class": ["on"], "aria-label": "현재 페이지"}
        else:
            a.attrs = {"class": ["page"]}
            go(a, f"list_{n}.html")
        (nxt or pg).insert_before(a) if nxt else pg.append(a)
    for el, n in ((first, 1), (prev, max(1, start - 1)), (nxt, min(last, start + 5)), (lst, last)):
        if el:
            go(el, f"list_{n}.html")


# ---------- 목록 ----------

def fill_policy_item(li, i, meta, url):
    set_text(li.find("span"), meta.get("bg-blue", ""))
    a = li.select_one("a.tit")
    set_text(a, meta.get("tit_txt-over1", ""))
    go(a, url)
    set_text(li.find("em"), meta.get("txt-over1", ""))


def fill_support_item(it, i, meta, url):
    go(it.select_one(".item-overlay"), url)
    title = meta.get("name_txt-over2", "")
    set_text(it.select_one(".item-overlay"), title)
    img = it.select_one(".img img")
    m = re.search(r"\.{3,}(\d+)\s*$", meta.get("item-overlay", ""))
    if img:
        img["src"] = f"{ORIGIN}/atch/getImg.do?atchFileSn={m.group(1)}&ordr=1" if m else f"{ORIGIN}/resource/cmm/img/politicsNoImage1.jpg"
        img["alt"] = title
    set_text(it.select_one(".cate"), meta.get("cate", ""))
    set_text(it.select_one(".name"), title)
    state = next((v for k, v in meta.items() if k.startswith("state")), "")
    st = it.select_one(".state")
    if st:
        st.string = state
        st["class"] = ["state", "bg-blue" if state == "모집중" else "bg-gray"]


def fill_row(tr, i, meta, url):
    for td in tr.find_all("td", attrs={"data-cell-header": True}):
        h = td["data-cell-header"]
        if h == "제목":
            a = td.find("a")
            target = a.find(class_="ti") or a
            target.string = re.sub(r"\s*New$", "", meta.get("제목", ""))
            go(a, url)
            for n in td.select(".new"):
                n.decompose()
        elif h in ("작성자", "이름"):
            td.string = "***"  # 개인정보: 원본 작성자 표기 미수집
        elif h == "첨부파일":
            pass
        elif td.find(class_="num"):
            td.find(class_="num").string = meta.get(h, "")
        else:
            td.string = meta.get(h, "")


def build_list(sec):
    tpl_list, _, name, size = SECTIONS[sec]
    items, details = load(name)
    if not items:
        return 0
    ids = list(items)
    last = max(1, -(-len(ids) // size))
    for p in range(1, last + 1):
        s = page(tpl_list)
        chunk = ids[(p - 1) * size: p * size]
        f = s.find("form", attrs={"name": "frm"})
        if sec in ("support",):
            proto = f.select_one(".feed-item")
            box, fill = proto.parent, fill_support_item
        elif sec in ("review", "notice"):
            proto = f.select_one("tbody tr:not(.top-fix)") or f.select_one("tbody tr")
            box, fill = proto.parent, fill_row
        else:
            proto = f.select_one("ul.policy-list li")
            box, fill = proto.parent, fill_policy_item
        proto = copy.copy(proto)
        if "top-fix" in proto.get("class", []):
            proto["class"] = [c for c in proto["class"] if c != "top-fix"]
        box.clear()
        for i in chunk:
            meta = items[i]
            el = copy.copy(proto)
            if sec == "notice" and meta.get("번호") == "상단고정":
                el["class"] = el.get("class", []) + ["top-fix"]
            fill(el, i, meta, view_url(sec, i, details, details.get(i, {}).get("url") or ORIGIN))
            box.append(el)
        # 총 건수 표시
        for strong in s.select(".fc-blue"):
            if re.fullmatch(r"[\d,]+", strong.get_text(strip=True)):
                strong.string = f"{len(ids):,}"
        paging(s, sec, p, last)
        finish(s, WEB / sec / f"list_{p}.html")
    return len(ids)


# ---------- 상세 ----------

def build_view(sec, rec):
    _, tpl_view, _, _ = SECTIONS[sec]
    s = page(tpl_view)
    f = s.find("form", attrs={"name": "frm"})
    if tpl_view == "policy_view":
        set_text(f.select_one(".policy-detail .title"), rec.get("제목"))
        for table in f.find_all("table"):
            sec_el = table.find_previous_sibling("strong")
            pre = sec_el.get_text(strip=True) + "." if sec_el else ""
            for th in table.find_all("th"):
                td = th.find_next_sibling("td")
                if not td:
                    continue
                v = rec.get(pre + th.get_text(" ", strip=True), "")
                td.clear()
                if v.startswith("http"):
                    a = s.new_tag("a", href=v, target="_blank", title="새 창 열림")
                    a["class"] = ["fc-blue"]
                    a.string = v
                    td.append(a)
                else:
                    multiline(s, td, v)
    elif tpl_view == "support_view":
        set_text(f.select_one(".tit strong"), rec.get("제목"))
        set_text(f.select_one(".cate"), rec.get("분류"))
        for li in f.select(".info li"):
            lab = li.find("em")
            k = re.sub(r"\s+", "", lab.get_text()) if lab else ""
            for c in list(li.contents):
                if c is not lab:
                    c.extract()
            li.append(" " + rec.get(k, ""))
        tags = f.select_one("ul.tag")
        if tags:
            tags.clear()
            for t in rec.get("태그", []):
                li = s.new_tag("li"); li.string = t; tags.append(li)
        img = f.select_one(".thum-img img")
        m = re.search(r"\.{3,}(\d+)\s*$", rec.get("목록", {}).get("item-overlay", ""))
        if img:
            img["src"] = f"{ORIGIN}/atch/getImg.do?atchFileSn={m.group(1)}&ordr=1" if m else f"{ORIGIN}/resource/cmm/img/politicsNoImage2.jpg"
        btn = f.select_one(".btn-group a")
        if btn and rec.get("링크"):
            btn["href"] = rec["링크"][0]
        body = f.select_one(".editor-text")
        body.clear()
        put_body(s, body, rec, para=True)
        att = f.select_one(".att-file")
        if att:
            att.decompose()
    else:  # review / notice
        set_text(f.select_one(".view-header h4"), rec.get("제목"))
        set_text(f.select_one(".view-header .tit strong.fc-blue"), rec.get("분류"))
        for li in f.select(".view-header .info li"):
            lab = li.find("i")
            k = lab.get_text(strip=True) if lab else ""
            for c in list(li.contents):
                if c is not lab:
                    c.extract()
            li.append(" " + ("***" if k == "이름" else rec.get(k, "")))
        body = f.select_one(".view-cont .txt")
        body.clear()
        put_body(s, body, rec)
        for el in f.select(".cmt-wrap, .att-file, .file-list"):
            el.decompose()
    for a in f.find_all("a", onclick=re.compile(r"goList")):
        go(a, "../list_1.html")
    finish(s, WEB / sec / "view" / f"{rec['id']}.html")


def put_body(s, el, rec, para=False):
    if rec.get("본문_html"):
        el.append(BeautifulSoup(rec["본문_html"], "html.parser"))
    else:
        multiline(s, el, rec.get("본문", ""), para)


def multiline(s, el, text, para=False):
    for n, line in enumerate((text or "").split("\n")):
        if para:
            p = s.new_tag("p"); p.string = line; el.append(p)
        else:
            if n:
                el.append(s.new_tag("br"))
            el.append(line)


def build_main():
    s = page("main")
    # 몽땅 비서 캐릭터·채팅창 (frontend/ai). module: 홈의 $(jQuery)와 이름이 안 겹치게. / 없는 주소: finish가 원본 주소로 안 바꾸게
    s.body.append(s.new_tag("script", type="module", src="ai/secretary.js"))
    finish(s, WEB / "index.html")


if __name__ == "__main__":
    counts = {}
    for sec, (_, _, name, _) in SECTIONS.items():
        _, details = load(name)
        for rec in details.values():
            build_view(sec, rec)
        counts[sec] = (build_list(sec), len(details))
    build_main()
    for sec, (n, d) in counts.items():
        print(f"{sec:8} 목록 {n:5}건 / 상세 {d:5}건")
