"""서류 찾기 시험 (인터넷·AI·DB 없이). 실행: .venv/bin/python -m unittest discover tests"""
import io
import unittest
import zipfile
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from langchain_core.messages import AIMessage

from app.docs import graph, nodes, state, store, web
from app.docs.files import read_file

POLICY = {"title": "청년 지원", "org": "서울시", "summary": "", "how": "", "period": "", "docs": "", "urls": []}


def zipped(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for k, v in files.items():
            z.writestr(k, v)
    return b.getvalue()


class Files(unittest.TestCase):
    hwpx = zipped({"Contents/section0.xml": '<s xmlns:h="x"><h:p><h:run><h:t>신청서 성명</h:t></h:run></h:p></s>'})

    def test_hwpx_docx_zip(self):
        self.assertEqual(read_file(self.hwpx), "신청서 성명")
        docx = zipped({"word/document.xml": '<w:d xmlns:w="x"><w:p><w:r><w:t>계획서</w:t></w:r></w:p></w:d>'})
        self.assertEqual(read_file(docx), "계획서")
        hml = '\ufeff<?xml version="1.0"?><HWPML><BODY><P><TEXT><CHAR>공고</CHAR><TABLE><P><TEXT><CHAR>표 안</CHAR></TEXT></P></TABLE></TEXT></P></BODY></HWPML>'.encode()
        self.assertEqual(read_file(hml), "공고\n표 안")
        self.assertIn("표 안", read_file(zipped({"공고.hml": hml})))
        text = read_file(zipped({"양식.hwpx": self.hwpx, "깨짐.hwpx": b"PK??"}))
        self.assertIn("신청서 성명", text)
        self.assertIn("깨짐.hwpx", text)

    def test_pdf(self):
        draw = b"BT /F1 12 Tf 20 100 Td (Form 1) Tj ET"
        objects = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
                   b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
                   b"<</Length %d>>stream\n%s\nendstream" % (len(draw), draw), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
        pdf, places = b"%PDF-1.4\n", []
        for i, o in enumerate(objects, 1):
            places.append(len(pdf))
            pdf += b"%d 0 obj%s\nendobj\n" % (i, o)
        start = len(pdf)
        pdf += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % p for p in places)
        pdf += b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % start
        self.assertEqual(read_file(pdf), "Form 1")
        self.assertIn("Form 1", read_file(zipped({"a.pdf": pdf})))

    def test_broken_file_is_empty(self):
        for b in (b"", b"PK\x03\x04??", b"\xd0\xcf\x11\xe0" + b"\xff" * 600, b"%PDF-1.4", b"<HWPML><P>"):
            self.assertEqual(read_file(b), "")


class Web(unittest.TestCase):
    def test_inside_addresses_are_blocked(self):
        for u in ("http://127.0.0.1:8080/", "http://localhost/", "http://169.254.169.254/latest", "http://[::1]/",
                  "http://10.0.0.1/", "file:///etc/passwd"):
            self.assertEqual(web.open_page(u)["kind"], "접근금지", u)

    def test_apply_button_is_never_clicked(self):
        with patch.object(web, "_browser") as b:
            self.assertEqual(web.open_page("https://a.kr/x#받기=신청하기")["kind"], "접근금지")
            b.assert_not_called()

    def test_parse(self):
        p = web.parse("""<a href="/f/1.do">신청서.hwp</a><a href="javascript:down(1)">계획서.hwpx (12 byte)</a>
                         <a href="/n">사업 공고</a><button>제출하기</button>""", "https://a.kr/b?c=1#z")
        self.assertEqual(p["files"], {"https://a.kr/f/1.do": "신청서.hwp", "https://a.kr/b?c=1#받기=계획서.hwpx": "계획서.hwpx"})
        self.assertEqual(p["links"], {"https://a.kr/n": "사업 공고"})

    def test_name_beside_download_button(self):
        p = web.parse("""<li><a>공고문.hwpx</a><p><a href="/afile/1"><span>다운로드</span></a></p></li>
                         <li><a>포스터.pdf</a><p><a href="/afile/2">다운로드</a></p></li>""", "https://a.kr/b")
        self.assertEqual(p["files"], {"https://a.kr/afile/1": "공고문.hwpx", "https://a.kr/afile/2": "포스터.pdf"})

    def test_blank_page_uses_browser(self):
        full = {"kind": "글", "text": "가" * 400, "links": {}, "files": {}}
        with patch.object(web, "_get", return_value=(200, "https://a.kr", {"content-type": "text/html"}, b"<div></div>")), \
             patch.object(web, "_browser", return_value=full) as b:
            self.assertEqual(web.open_page("https://a.kr"), full)
            b.assert_called_once()

    def test_refusal_is_respected(self):
        for status in (401, 403, 429):   # 거절당하면 진짜 브라우저로 다시 들어가 보지 않는다
            with patch.object(web, "_get", return_value=(status, "https://a.kr", {}, b"")), patch.object(web, "_browser") as b:
                self.assertEqual(web.open_page("https://a.kr")["kind"], "접속실패")
                b.assert_not_called()

    def test_redirect_is_checked_again(self):
        def check(u):
            if "inside" in u:
                raise web.Blocked

        class R(dict):
            status_code, headers = 302, {}
            __enter__ = lambda s: s
            __exit__ = lambda *a: None
        with patch.object(web.requests.Session, "get", return_value=R()) as get, \
             patch.object(web.requests.Session, "get_redirect_target", return_value="http://inside/"):
            with self.assertRaises(web.Blocked):
                web._get("https://a.kr", check)
            get.assert_called_once()


def last(news):
    """내보내는 소식은 흘려보내고 마지막에 돌려주는 것만"""
    while True:
        try:
            next(news)
        except StopIteration as end:
            return end.value


def finder(card):
    def find(no):
        yield "step", {}
        return card
    return find


def ai(*calls):
    return AIMessage("", tool_calls=[{"name": n, "args": a, "id": str(i)} for i, (n, a) in enumerate(calls)])


def doc(**k):
    return {"name": "신청서", "who": None, "kind": "빈칸 채우는 양식", "form_url": "f", "quote": "신청서 1부", "url": "p", **k}


class Nodes(unittest.TestCase):
    """노드 하나씩"""
    def check(self, *docs, status="찾음", form=None, searches=0):
        s = {"policy": POLICY, "messages": [ai(("Finish", {"status": status, "docs": list(docs), "note": ""}))],
             "sources": {"p": nodes.norm("제출서류: 신청서 1부, 등본 1부")}, "files": {"f": ("신청서.hwp", "p")},
             "verdicts": {}, "tries": 0, "opens": 5, "turns": 1, "searches": searches}
        with patch.object(nodes, "check_form", return_value=form or {"status": "확인됨"}), patch.object(nodes, "search", return_value="[]"):
            return nodes.check(s)

    def test_form_status(self):
        def st(**k):
            v = {"blank_form": True, "other_region": False, "same_program": "같음", "year": 2026, "reason": "", **k}
            return nodes.form_status(nodes.Verdict(**v), 2026)
        self.assertEqual([st(), st(year=2025), st(year=None), st(same_program="다름"), st(same_program="모름"), st(blank_form=False), st(other_region=True)],
                         ["확인됨", "확인 필요", "확인 필요", "아님", "확인 필요", "아님", "아님"])

    def test_period(self):
        def got(quote, end, kind="기간", text=None):
            p = {"kind": kind, "end": end, "budget": False, "quote": quote, "url": "딴 주소"}
            return nodes.check_period(p, {"p": nodes.norm(text or f"앞 {quote} 뒤")})[0]
        for quote, end in [("2026. 2. 4.(수) 14:00 ~ 2. 13.(금) 11:00", "2026-02-13"), ("2026.2.1. ~ 12.10.", "2026-12-10"),
                           ("’26. 1월~11월", "2026-11-30"), ("2026년 5월 6일부터 5월 19일까지", "2026-05-19"), ("2026-12-01~2027-01-04", "2027-01-04")]:
            self.assertEqual(got(quote, end)["url"], "p", quote)
        self.assertIsNone(got("2026.2.1. ~ 12.10.", "2026-12-31"))       # 문장에 없는 날
        self.assertIsNone(got("2026.2.1. ~ 12.10.", "2027-12-10"))       # 문장에 없는 해
        self.assertIsNone(got("2.1. ~ 12.10.", "2026-12-10"))            # 몇 년도인지 안 적힘
        self.assertIsNone(got("’26. 1월~11월", "2026-11-15"))
        self.assertIsNone(got("2026년 5월까지", None))
        self.assertIsNone(got("2026.2.1. ~ 12.10.", "2026-12-10", text="다른 글"))   # 지어낸 문장
        self.assertIsNone(got("올해 조기 마감되었습니다", "2026-12-10", kind="마감됨")["end"])
        self.assertIsNone(got("2. 13.까지 (예산 소진 시 조기 마감)", None, kind="마감됨"))   # 마감될 수 있다는 말일 뿐
        self.assertEqual(nodes.check_period(None, {}), (None, None))
        always = {"kind": "상시", "end": None, "budget": False, "quote": "연중 접수", "url": "p"}
        for other in (False, True):   # 진짜 적힌 문장이라도 다른 지역 것이면 버린다
            self.assertEqual(nodes.check_period(always | {"other_region": other}, {"p": "연중접수"})[0] is None, other)

    def test_period_only_from_official_sites(self):
        seen = dict.fromkeys(["https://www.sb.go.kr/a", "https://copy.com/policy/1", "https://www.artloan.kr/b", "DB"], "글")
        self.assertEqual(list(nodes.official(seen, ["https://artloan.kr/"])), ["https://www.sb.go.kr/a", "https://www.artloan.kr/b"])

    def test_form_at_the_end_of_a_long_file_is_shown(self):
        text = "안내 서류 문장입니다. " * 9000 + "\n서식 1 참여 신청서\n성명 (빈칸)"
        book = nodes.copy_book({"files": {"f": ("지침.hwp", "p")}})
        with patch.object(nodes, "open_page", return_value={"kind": "파일", "name": "지침.hwp", "text": text}), patch.object(nodes, "llm") as llm:
            self.assertIn("서식 1 참여 신청서", nodes.show(book, "f"))
            ask = llm().with_structured_output().invoke
            ask.return_value = nodes.Verdict(blank_form=True, other_region=False, same_program="같음", year=2026, reason="")
            nodes.check_form(POLICY, book, "참여 신청서", "f")
        self.assertIn("성명 (빈칸)", ask.call_args[0][0][1].content)

    def test_good_doc_passes(self):
        r = self.check(doc())
        self.assertEqual((r["status"], r["problems"], r["docs"][0]["form"]["status"]), ("찾음", [], "확인됨"))

    def test_made_up_quote_is_dropped(self):
        r = self.check(doc(quote="없는 문장"))
        self.assertEqual((r["status"], r["docs"], len(r["problems"])), ("못찾음", [], 2))   # 지어낸 인용, 시행지침 안 봄

    def test_not_open_yet(self):
        def got(quote, searches=1):
            later = {"kind": "모집전", "end": None, "budget": False, "quote": quote, "url": "DB"}
            s = {"policy": POLICY, "messages": [ai(("Finish", {"status": "찾음", "docs": [doc(kind=nodes.ISSUED)], "period": later, "note": ""}))],
                 "sources": {"p": nodes.norm("신청서 1부"), "DB": nodes.norm("모집 시기는 추후 공고 예정. 지자체 공고에 따라 신청")},
                 "verdicts": {}, "tries": 0, "opens": 5, "turns": 1, "searches": searches}
            r = nodes.check(s)
            return r["status"], len(r["docs"]), len(r["problems"])
        self.assertEqual(got("모집 시기는 추후 공고 예정"), ("모집전", 0, 0))
        self.assertEqual(got("모집 시기는 추후 공고 예정", searches=0), ("모집전", 0, 1))   # 벌써 모집하는지 찾아보고 말해야 한다
        self.assertEqual(got("지자체 공고에 따라 신청"), ("찾음", 1, 1))                     # 나중이라는 말이 없다
        self.assertEqual(got("내년에 모집 예정"), ("찾음", 1, 1))                           # 지어낸 문장

    def test_not_open_yet_needs_words_in_the_policy(self):
        for how, status in (("지자체 공고에 따라 신청\n모집은 추후 별도 공고 예정", "모집전"), ("구청에 신청", "못찾음"), (None, "못찾음")):
            with patch.dict(POLICY, how=how):
                r = self.check(status="모집전", searches=1)   # AI가 근거 문장을 안 적음
            self.assertEqual((r["status"], bool(r["problems"])), (status, status == "못찾음"), how)
        self.assertEqual(r["period"], None)

    def test_quote_about_other_doc_is_dropped(self):
        self.assertEqual(self.check(doc(name="납세증명서", kind=nodes.ISSUED))["docs"], [])

    def test_wrong_address_of_real_quote_is_fixed(self):
        self.assertEqual(self.check(doc(url="딴 주소", kind=nodes.ISSUED))["docs"][0]["url"], "p")

    def test_wrong_form_is_removed_but_doc_stays(self):
        r = self.check(doc(), status="못찾음", form={"status": "아님", "reason": "다른 사업"})
        self.assertEqual((r["status"], r["docs"][0]["form"]), ("찾음", None))

    def test_unreadable_form_needs_check(self):
        for kind in ("접근금지", "접속실패"):
            book = nodes.copy_book({"files": {"f": ("신청서.pdf", "p")}})
            with patch.object(nodes, "open_page", return_value={"kind": kind}):
                self.assertEqual(nodes.check_form(POLICY, book, "신청서", "f")["status"], "확인 필요")

    def test_unknown_address_and_open_limit(self):
        urls = [f"https://a.kr/{i}" for i in range(20)]
        s = {"messages": [ai(*(("OpenPage", {"url": u}) for u in ["https://made.up", *urls]))], "seen": set(urls), "opens": 0, "searches": 0}
        with patch.object(nodes, "open_page", return_value={"kind": "접속실패"}) as o:
            r = nodes.use_tools(s)
        self.assertEqual((o.call_count, r["opens"], len(r["messages"])), (state.MAX_OPEN, state.MAX_OPEN, 21))
        self.assertNotIn("https://made.up", r["pages"])
        self.assertNotIn("pages", s)   # 받은 기록장은 건드리지 않는다

    def test_load_policy_keeps_dates_separate_from_urls(self):
        row = ("청년 월세", "서울시", "설명", "신청 방법", "2026-01-01~2026-12-31", "신청서", "월 20만원", "나이 19~39",
               date(2026, 5, 6), date(2026, 5, 19), date(2026, 1, 1),
               "www.apply.kr", "https://ref1.kr", None)

        class FakeDB:
            def __enter__(self): return self
            def __exit__(self, *a): return None
            def execute(self, sql, params=None):
                return SimpleNamespace(fetchone=lambda: row)

        with patch.object(nodes.psycopg, "connect", return_value=FakeDB()):
            p = nodes.load_policy("123")
        self.assertEqual(p["period"], "2026-01-01~2026-12-31")
        self.assertEqual(p["apply_start"], date(2026, 5, 6))
        self.assertEqual(p["apply_end"], date(2026, 5, 19))
        self.assertEqual(p["biz_start"], date(2026, 1, 1))
        self.assertEqual(p["urls"], ["https://www.apply.kr", "https://ref1.kr"])

    def test_prepare_adds_past_round_hint_only_when_apply_end_passed(self):
        today = date(2026, 12, 27)
        past_line = "우리 자료의 신청 기간은 이미 끝난 지난 회차다. 새 모집 공고가 나왔는지 먼저 검색한다."
        for end, expected in ((date(2026, 9, 9), True), (today, False), (None, False)):
            p = POLICY | {"apply_end": end}
            with patch.object(nodes, "load_policy", return_value=p), patch.object(nodes, "search", return_value="[]"), \
                    patch.object(nodes, "today_kst", return_value=today):
                r = nodes.prepare({"no": "1"})
            self.assertEqual(past_line in r["messages"][1].content, expected, end)


class Graph(unittest.TestCase):
    """AI 대신 정해 둔 답을 넣고 그래프가 지나가는 길을 본다"""
    def run_graph(self, *answers, policy=POLICY):
        seen = []

        class FakeAI:
            def bind_tools(self, tools, tool_choice, **k):
                seen.append(tool_choice)
                return self

            def invoke(self, messages):
                return answers[min(len(seen), len(answers)) - 1]
        with patch.object(nodes, "llm", return_value=FakeAI()), patch.object(nodes, "load_policy", return_value=policy), \
             patch.object(nodes, "search", return_value="[]"):
            path = [name for step in graph.graph.stream({"no": "1"}, {"recursion_limit": 50}, stream_mode="updates") for name in step]
        return path, seen

    done = ai(("Finish", {"status": "서류필요없음", "docs": [], "note": ""}))
    lost = ai(("Finish", {"status": "못찾음", "docs": [], "note": ""}))
    look = ai(("Search", {"query": "q", "site": None}))

    def test_straight(self):
        self.assertEqual(self.run_graph(self.look, self.done)[0], ["prepare", "find", "use_tools", "find", "check", "card"])

    def test_goes_back_only_once(self):
        bad = ai(("Finish", {"status": "찾음", "docs": [doc(quote="신청서 없는 문장")], "note": ""}))
        with patch.object(nodes, "MIN_OPEN", 0):
            self.assertEqual(self.run_graph(bad)[0], ["prepare", "find", "check", "find", "check", "card"])

    def test_giving_up_early_does_not_use_the_retry(self):
        path, _ = self.run_graph(self.lost)
        self.assertEqual((path.count("check"), path[-1]), (state.MAX_OPEN + 2, "card"))   # +1은 시행지침을 찾아 준 뒤

    def test_not_found_gets_the_guideline_search_once(self):
        with patch.object(nodes, "MIN_OPEN", 0):
            self.assertEqual(self.run_graph(self.lost)[0], ["prepare", "find", "check", "find", "check", "card"])

    def test_finish_with_other_tool_waits(self):
        both = ai(("Search", {"query": "q", "site": None}), ("Finish", self.done.tool_calls[0]["args"]))
        self.assertEqual(self.run_graph(both, self.done)[0], ["prepare", "find", "use_tools", "find", "check", "card"])

    def test_endless_search_is_forced_to_finish(self):
        path, choices = self.run_graph(*[self.look] * (state.MAX_TURN - 1), self.lost)
        self.assertEqual((len(choices), choices[-1], choices[-2], path[-1]), (state.MAX_TURN, "Finish", "required", "card"))

    def test_news_comes_while_searching(self):
        hits = {"results": [{"title": "공고", "url": "https://a.go.kr/1", "content": "글"}]}
        answers = iter([ai(("Search", {"query": "월세", "site": "a.go.kr"})), ai(("OpenPage", {"url": "https://a.go.kr/1"})), self.done])
        with patch.object(nodes, "llm") as llm, patch.object(nodes, "load_policy", return_value=POLICY), patch.object(nodes.requests, "post") as post, \
                patch.object(nodes, "open_page", return_value={"kind": "접속실패"}) as opened:
            llm().bind_tools().invoke.side_effect = lambda m: next(answers)
            post.return_value.json.return_value = hits
            news, got = graph.find_docs("1"), []
            for name, data in news:
                got.append((name, data["text"]))
                if data.get("kind") == "열기":
                    self.assertEqual(data["url"], "https://a.go.kr/1")
            opened.assert_called_once()
        self.assertEqual(got, [("step", "서울시 청년 지원 신청서 공고 (seoul.go.kr 안에서)"), ("found", "1건"),   # AI보다 먼저 코드가 서울시에서 찾는다
                               ("step", "월세 (a.go.kr 안에서)"), ("found", "1건"), ("step", "a.go.kr/1"), ("found", "안 열렸어요"),
                               ("step", "찾은 내용이 공고에 진짜 적혀 있는지 보기")])

    def test_unknown_policy_stops(self):
        self.assertEqual(self.run_graph(self.done, policy=None)[0], ["prepare"])


class Store(unittest.TestCase):
    def ask(self, saved, **save):
        """→ (받은 카드, 새로 찾았나, 저장했나)"""
        with patch.object(store, "load", return_value=saved), patch.object(store, "find_docs", side_effect=finder({"status": "새것"})) as find, \
                patch.object(store, "save", **save) as put:
            return last(store.get_docs("1"))["status"], find.called, put.called

    def test_saved_first_then_search(self):
        ago = lambda **t: datetime.now(timezone.utc) - timedelta(**t)
        self.assertEqual(self.ask(({"status": "찾음"}, ago(days=6))), ("찾음", False, False))
        self.assertEqual(self.ask(({"status": "못찾음"}, ago(hours=23))), ("못찾음", False, False))
        for saved in (None, ({"status": "찾음"}, ago(days=7)), ({"status": "못찾음"}, ago(days=1))):
            self.assertEqual(self.ask(saved), ("새것", True, True))

    def test_result_survives_failed_save(self):
        with self.assertLogs(level="ERROR"):
            self.assertEqual(self.ask(None, side_effect=store.psycopg.OperationalError)[0], "새것")

    def test_unknown_policy_is_not_saved(self):
        with patch.object(store, "load", return_value=None), patch.object(store, "find_docs", side_effect=finder(None)), patch.object(store, "save") as put:
            self.assertIsNone(last(store.get_docs("9")))
        put.assert_not_called()


if __name__ == "__main__":
    unittest.main()
