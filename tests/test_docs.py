"""서류 찾기 시험 (인터넷·AI·DB 없이). 실행: .venv/bin/python -m unittest discover tests"""
import io
import unittest
import zipfile
from unittest.mock import patch

from langchain_core.messages import AIMessage

from app.docs import graph, nodes, state, web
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
        text = read_file(zipped({"양식.hwpx": self.hwpx, "깨짐.hwpx": b"PK??"}))
        self.assertIn("신청서 성명", text)
        self.assertIn("깨짐.hwpx", text)

    def test_broken_file_is_empty(self):
        for b in (b"", b"PK\x03\x04??", b"\xd0\xcf\x11\xe0" + b"\xff" * 600, b"%PDF-1.4"):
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


def ai(*calls):
    return AIMessage("", tool_calls=[{"name": n, "args": a, "id": str(i)} for i, (n, a) in enumerate(calls)])


def doc(**k):
    return {"name": "신청서", "who": None, "kind": "빈칸 채우는 양식", "form_url": "f", "quote": "신청서 1부", "url": "p", **k}


class Nodes(unittest.TestCase):
    """노드 하나씩"""
    def check(self, *docs, status="찾음", form=None):
        s = {"policy": POLICY, "messages": [ai(("Finish", {"status": status, "docs": list(docs), "note": ""}))],
             "sources": {"p": nodes.norm("제출서류: 신청서 1부, 등본 1부")}, "files": {"f": ("신청서.hwp", "p")},
             "verdicts": {}, "tries": 0, "opens": 5, "turns": 1}
        with patch.object(nodes, "check_form", return_value=form or {"status": "확인됨"}):
            return nodes.check(s)

    def test_form_status(self):
        def st(**k):
            v = {"blank_form": True, "same_program": "같음", "year": 2026, "reason": "", **k}
            return nodes.form_status(nodes.Verdict(**v), 2026)
        self.assertEqual([st(), st(year=2025), st(year=None), st(same_program="다름"), st(same_program="모름"), st(blank_form=False)],
                         ["확인됨", "확인 필요", "확인 필요", "아님", "확인 필요", "아님"])

    def test_good_doc_passes(self):
        r = self.check(doc())
        self.assertEqual((r["status"], r["problems"], r["docs"][0]["form"]["status"]), ("찾음", [], "확인됨"))

    def test_made_up_quote_is_dropped(self):
        r = self.check(doc(quote="없는 문장"))
        self.assertEqual((r["status"], r["docs"], len(r["problems"])), ("못찾음", [], 1))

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
        self.assertEqual((path.count("check"), path[-1]), (state.MAX_OPEN + 1, "card"))

    def test_finish_with_other_tool_waits(self):
        both = ai(("Search", {"query": "q", "site": None}), ("Finish", self.done.tool_calls[0]["args"]))
        self.assertEqual(self.run_graph(both, self.done)[0], ["prepare", "find", "use_tools", "find", "check", "card"])

    def test_endless_search_is_forced_to_finish(self):
        path, choices = self.run_graph(*[self.look] * (state.MAX_TURN - 1), self.lost)
        self.assertEqual((len(choices), choices[-1], choices[-2], path[-1]), (state.MAX_TURN, "Finish", "required", "card"))

    def test_unknown_policy_stops(self):
        self.assertEqual(self.run_graph(self.done, policy=None)[0], ["prepare"])


if __name__ == "__main__":
    unittest.main()
