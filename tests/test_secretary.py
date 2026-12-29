"""비서 시험 (인터넷·AI·DB 없이). 실행: .venv/bin/python -m unittest discover tests"""
import json
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import config, secretary
from app.docs.web import BUTTON
from app.main import app
from test_docs import finder, last

TODAY = date(2026, 12, 27)


def policy(no, title, end=None, sido="전국"):
    return {"no": no, "title": title, "org": "기관", "sido": [sido], "end": end}


class Match(unittest.TestCase):
    def names(self, name, policies, sido=None):
        return tuple([p["no"] for p in part] for part in secretary.match(name, policies, sido, TODAY))

    def test_spacing_and_tail_do_not_matter(self):
        self.assertEqual(self.names("청년월세지원", [policy("1", "2026 청년 월세 지원"), policy("2", "문화패스")]), (["1"], []))

    def test_closed_policy_is_not_swapped_for_a_similar_one(self):
        ps = [policy("1", "청년수당 지원", date(2026, 5, 29)), policy("2", "자립준비청년 자립수당 지원")]
        self.assertEqual(self.names("청년수당", ps), ([], ["1"]))

    def test_city_and_year_do_not_change_the_answer(self):
        ps = [policy("1", "서울시 청년해외봉사단 사업", date(2025, 5, 20)), policy("2", "2026 청년 월세 지원")]
        self.assertEqual(self.names("서울시 청년 월세", ps), (["2"], []))
        ps = [policy("2", "2026 청년수당 지원", date(2026, 5, 29)), policy("1", "서울 청년수당", date(2025, 3, 31))]
        self.assertEqual(self.names("서울 청년수당", ps), ([], ["2", "1"]))   # 최신이 앞

    def test_last_day_is_open(self):
        self.assertEqual(self.names("문화패스", [policy("1", "문화패스", TODAY)]), (["1"], []))

    def test_my_region_comes_first(self):
        ps = [policy("1", "월세 지원", sido="부산"), policy("2", "월세 지원", sido="서울")]
        self.assertEqual(self.names("월세 지원", ps, "서울"), (["2", "1"], []))

    def test_nothing_similar(self):
        self.assertEqual(self.names("로켓 만들기", [policy("1", "월세 지원")]), ([], []))
        self.assertEqual(self.names("!", [policy("1", "월세 지원")]), ([], []))


class Talk(unittest.TestCase):
    def test_chosen_policy_goes_straight_to_finder(self):
        form = {"name": "신청서.hwp", "url": f"https://a.kr/b{BUTTON}신청서.hwp", "page": "https://a.kr/b", "status": "확인 필요", "reason": "까닭"}
        card = {"title": "월세 지원", "status": "찾음", "note": "", "urls": ["https://a.kr"], "log": ["비밀"], "problems": [],
                "period": {"kind": "마감됨", "end": None, "budget": True, "quote": "조기 마감되었습니다", "url": "https://a.kr/b"},
                "docs": [{"name": "신청서", "who": None, "kind": "빈칸 채우는 양식", "quote": "신청서", "url": "https://a.kr/b", "form": form},
                         {"name": "등본", "who": None, "kind": "떼 오는 서류", "quote": "등본", "url": "DB", "form": None}]}
        with patch.object(secretary, "get_docs", side_effect=finder(card)), patch.object(secretary, "llm") as llm:
            r = last(secretary.talk("월세 지원", {}, "1"))
        llm.assert_not_called()
        self.assertEqual(r["result"]["docs"][0]["form"],
                         {"name": "신청서.hwp", "url": "https://a.kr/b", "direct": False, "checked": False, "reason": "까닭"})
        self.assertIsNone(r["result"]["docs"][1]["form"])
        self.assertNotIn("log", r["result"])
        self.assertEqual(r["result"]["no"], "1")   # 화면의 "이 서류 작성하기" 버튼이 이 번호로 스레드를 연다
        self.assertIn("이미 마감됐다고 나와요", r["reply"])
        self.assertEqual(r["result"]["urls"], ["https://a.kr", "https://a.kr/b"])

    def test_when(self):
        def say(end=None, kind="기간", budget=False):
            return secretary.when({"kind": kind, "end": end, "budget": budget, "quote": "원문", "url": "u"}, TODAY)
        self.assertIn("확인하지 못했어요", secretary.when(None, TODAY))
        self.assertIn("2026.12.27까지로", say("2026-12-27"))   # 마지막 날까지는 신청할 수 있다
        self.assertIn("끝난 것으로", say("2026-12-26"))
        self.assertIn("지난 공고", say("2025-12-31"))
        self.assertIn("일찍 끝날 수", say(kind="상시", budget=True))
        self.assertIn("마다 달라요", say(kind="나뉨"))
        self.assertIn("나중에 따로 공고", say(kind="모집전"))
        self.assertIn("(공고에 적힌", say(kind="상시"))
        self.assertIn("(정책 안내에 적힌", secretary.when({"kind": "모집전", "end": None, "budget": False, "quote": "원문", "url": "DB"}, TODAY))

    def test_unknown_number(self):
        with patch.object(secretary, "get_docs", side_effect=finder(None)):
            self.assertIsNone(last(secretary.talk("x", {}, "9"))["result"])

    def test_finder_only_runs_after_choosing(self):
        want = secretary.Request(want="서류", policy="월세 지원")
        with patch.object(secretary, "llm") as llm, patch.object(secretary, "get_docs") as find, \
                patch.object(secretary, "load_titles", return_value=[policy("1", "월세 지원")]):
            llm().with_structured_output().invoke.return_value = want
            r = last(secretary.talk("월세 지원 신청서 줘", {}, None))
        find.assert_not_called()
        self.assertEqual(r["choices"], [{"no": "1", "label": "월세 지원 (기관)", "want": "서류"}])

    def ask_intro(self, text, policies):
        p = {"title": "월세 지원", "org": "기관", "summary": "월세를 도와줘요", "support": "월 200,000원", "who": "", "how": "", "urls": ["https://a.kr"]}
        with patch.object(secretary, "llm") as llm, patch.object(secretary, "get_docs") as find, \
                patch.object(secretary, "load_titles", return_value=policies), patch.object(secretary, "load_policy", return_value=p):
            llm().with_structured_output().invoke.return_value = secretary.Request(want="소개", policy="월세 지원")
            llm().stream.return_value = [SimpleNamespace(content=c) for c in text]   # 한 글자씩 온다
            self.shown = []
            def watch():
                self.reply = yield from secretary.talk("월세 지원이 뭐야?", {}, None)
            self.shown = "".join(data["text"] for name, data in watch() if name == "token")
            r = self.reply
        find.assert_not_called()
        return r

    def test_introduce(self):
        r = self.ask_intro("월 200,000원을 줘요.", [policy("1", "월세 지원", date(2020, 1, 1))])   # 끝난 정책도 소개한다
        self.assertIn("200,000원을 줘요", r["reply"])
        self.assertTrue(self.shown and r["reply"].startswith(self.shown))
        self.assertEqual(r["choices"], [{"no": "1", "label": "이 정책 서류 찾기", "want": "서류"}])
        self.assertEqual(r["result"]["urls"], ["https://a.kr"])

    def test_made_up_number_is_dropped(self):
        r = self.ask_intro("월 30만원을 줘요.", [policy("1", "월세 지원")])
        self.assertNotIn("30만원", r["reply"])
        self.assertNotIn("3", self.shown)   # 지어낸 숫자는 잠깐이라도 보이면 안 된다
        self.assertIn("월 200,000원", r["reply"])

    def test_same_names_are_asked_first(self):
        r = self.ask_intro("", [policy("1", "월세 지원"), policy("2", "월세 지원")])
        self.assertEqual([(c["no"], c["want"]) for c in r["choices"]], [("1", "소개"), ("2", "소개")])



class Door(unittest.TestCase):
    """Spring이 부르는 창구"""
    def ask(self, key="k", **body):
        with patch.object(config, "AI_INTERNAL_KEY", "k"):
            return TestClient(app).post("/internal/ai/assistant", headers={"X-Internal-Key": key}, json={"message": "안녕", "profile": {}, **body})

    def test_wrong_key_is_stopped(self):
        with patch.object(secretary, "talk") as talk:
            self.assertEqual([self.ask(k).status_code for k in ("", "x")], [401, 401])
        talk.assert_not_called()

    def test_chosen_policy_is_passed_and_news_is_sent(self):
        with patch.object(secretary, "talk", side_effect=lambda *a: finder({"reply": "두\n줄"})("")) as talk:
            r = self.ask(policyNo="7", want="소개")
        talk.assert_called_once_with("안녕", {}, "7", "소개")
        self.assertEqual(r.text, "event: step\ndata: {}\n\nevent: done\ndata: " + json.dumps({"reply": "두\n줄"}) + "\n\n")

    def test_failure_in_the_middle(self):
        with patch.object(secretary, "talk", side_effect=RuntimeError("비밀")), self.assertLogs(level="ERROR"):
            r = self.ask()
        self.assertIn("event: error", r.text)
        self.assertNotIn("비밀", r.text)


if __name__ == "__main__":
    unittest.main()
