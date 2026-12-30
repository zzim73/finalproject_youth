"""비서 시험 (인터넷·AI·DB 없이). 실행: .venv/bin/python -m unittest discover tests"""
import json
import unittest
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import config, secretary
from app.docs.web import BUTTON
from app.main import app
from test_docs import finder, last

TODAY = date(2026, 12, 27)


def policy(no, title, apply_end=None, sido="전국", apply_start=None, biz_start=None, biz_end=None, label="상시"):
    return {"no": no, "title": title, "org": "기관", "sido": [sido],
            "apply_start": apply_start, "apply_end": apply_end, "biz_start": biz_start, "biz_end": biz_end, "label": label}


class Match(unittest.TestCase):
    def names(self, name, policies, sido=None):
        return [p["no"] for p in secretary.match(name, policies, sido)]

    def test_spacing_and_tail_do_not_matter(self):
        self.assertEqual(self.names("청년월세지원", [policy("1", "2026 청년 월세 지원"), policy("2", "문화패스")]), ["1"])

    def test_closed_policy_is_not_swapped_for_a_similar_one(self):
        ps = [policy("1", "청년수당 지원", date(2026, 5, 29)), policy("2", "자립준비청년 자립수당 지원")]
        self.assertEqual(self.names("청년수당", ps), ["1"])

    def test_city_and_year_do_not_change_the_answer(self):
        ps = [policy("1", "서울시 청년해외봉사단 사업", date(2025, 5, 20)), policy("2", "2026 청년 월세 지원")]
        self.assertEqual(self.names("서울시 청년 월세", ps), ["2"])
        ps = [policy("2", "2026 청년수당 지원", date(2026, 5, 29)), policy("1", "서울 청년수당", date(2025, 3, 31))]
        self.assertEqual(self.names("서울 청년수당", ps), ["2", "1"])   # 최신이 앞

    def test_last_day_is_open(self):
        p = policy("1", "문화패스", TODAY)
        self.assertEqual(self.names("문화패스", [p]), ["1"])
        self.assertEqual(secretary.period_tag(p, TODAY), (False, ""))   # 오늘 마감은 지난 신청 표시 없음

    def test_my_region_comes_first(self):
        ps = [policy("1", "월세 지원", sido="부산"), policy("2", "월세 지원", sido="서울")]
        self.assertEqual(self.names("월세 지원", ps, "서울"), ["2", "1"])

    def test_national_scholarship_order_and_rent_both_shown(self):
        # 남는 조각이 적은 기본형이 앞 (이름 끝의 지원·사업·운영은 세지 않음)
        ps = [policy("1", "이공계 우수학생 국가장학금"), policy("2", "국가장학금 지원", date(2026, 9, 9))]
        self.assertEqual(self.names("국가장학금", ps, "서울"), ["2", "1"])
        # 끝난 국토부 정책도 열려 있는 서울 정책과 함께 나온다
        rent = [policy("1", "청년월세 지원(국토부)", date(2026, 2, 25), sido="전국"),
                policy("2", "서울시 청년월세지원", date(2027, 5, 19), sido="서울")]
        self.assertEqual(self.names("월세 지원", rent, "서울"), ["2", "1"])

    def test_nothing_similar(self):
        self.assertEqual(self.names("로켓 만들기", [policy("1", "월세 지원")]), [])
        self.assertEqual(self.names("!", [policy("1", "월세 지원")]), [])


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
        self.assertIn("2026.12.26에 끝난 지난 공고예요. 새 공고가 있는지 확인해 주세요.", say("2026-12-26"))
        self.assertIn("지난 공고", say("2025-12-31"))
        self.assertIn("일찍 끝날 수", say(kind="상시", budget=True))
        self.assertIn("마다 달라요", say(kind="나뉨"))
        self.assertIn("나중에 따로 공고", say(kind="모집전"))
        self.assertIn("(공고에 적힌", say(kind="상시"))
        self.assertIn("(정책 안내에 적힌", secretary.when({"kind": "모집전", "end": None, "budget": False, "quote": "원문", "url": "DB"}, TODAY))

    def test_upcoming_fallback_when_notice_period_missing(self):
        card = {"title": "새 정책", "status": "못찾음", "note": "", "urls": [], "log": [], "problems": [], "period": None, "docs": []}
        upcoming_db = {"apply_start": date(2027, 1, 1), "apply_end": None, "biz_start": None}
        with patch.object(secretary, "get_docs", side_effect=finder(card)), \
                patch.object(secretary, "load_policy", return_value=upcoming_db), \
                patch.object(secretary, "today_kst", return_value=TODAY):
            r = last(secretary.talk("새 정책", {}, "1"))
        self.assertIn("2027.01.01부터 시작하는 것으로 나와요. 모집 공고는 아직 찾지 못했어요.", r["reply"])
        # 공고에서 읽은 기간이 있으면 DB 시작 전 날짜보다 공고 기간이 먼저
        card_with_period = card | {"period": {"kind": "상시", "end": None, "budget": False, "quote": "연중 상시", "url": "https://a.kr"}}
        with patch.object(secretary, "get_docs", side_effect=finder(card_with_period)), \
                patch.object(secretary, "load_policy", return_value=upcoming_db) as lp, \
                patch.object(secretary, "today_kst", return_value=TODAY):
            r2 = last(secretary.talk("새 정책", {}, "1"))
        lp.assert_not_called()
        self.assertIn("언제든 신청할 수 있다고 나와요", r2["reply"])

    def test_closed_and_upcoming_buttons(self):
        ps = [
            policy("1", "국가장학금 지원", apply_end=date(2026, 9, 9)),
            policy("2", "이공계 우수학생 국가장학금", apply_end=TODAY),
            policy("3", "국가장학금 사업", biz_end=date(2026, 10, 1)),
            policy("4", "국가장학금 내년", apply_start=date(2027, 1, 1)),
            policy("5", "국가장학금 사업시작", biz_start=date(2027, 2, 1)),
        ]
        want = secretary.Request(want="서류", policy="국가장학금")
        with patch.object(secretary, "llm") as llm, patch.object(secretary, "load_titles", return_value=ps), \
                patch.object(secretary, "today_kst", return_value=TODAY):
            llm().with_structured_output().invoke.return_value = want
            r = last(secretary.talk("국가장학금 서류", {}, None))
        labels = {c["no"]: c["label"] for c in r["choices"]}
        self.assertEqual(r["choices"][0]["no"], "1")
        self.assertIn("지난 신청 2026.09.09까지", labels["1"])
        self.assertNotIn("지난 신청", labels["2"])
        self.assertIn("사업 기간 끝남", labels["3"])
        self.assertIn("2027.01.01부터", labels["4"])
        self.assertIn("2027.02.01부터", labels["5"])
        # 신청 마감일만 있고 신청 시작일이 없으면 사업 시작일이 뒤라도 시작 전으로 보지 않는다
        p_end_only = policy("6", "국가장학금", apply_end=date(2027, 3, 1), biz_start=date(2027, 2, 1))
        self.assertEqual(secretary.period_tag(p_end_only, TODAY), (False, ""))

    def test_same_policy_changes_status_by_today_only(self):
        p = policy("1", "월세 지원", apply_start=date(2026, 12, 28), apply_end=date(2026, 12, 31), label=None)
        self.assertEqual(secretary.period_tag(p, date(2026, 12, 27)), (False, "2026.12.28부터"))
        self.assertEqual(secretary.period_tag(p, date(2026, 12, 28)), (False, ""))
        self.assertEqual(secretary.period_tag(p, date(2026, 12, 31)), (False, ""))
        self.assertEqual(secretary.period_tag(p, date(2027, 1, 1)), (True, "지난 신청 2026.12.31까지"))

    def test_period_tag_unknown_vs_open(self):
        self.assertEqual(secretary.period_tag(policy("1", "정책", label="마감"), TODAY), (False, "신청 기간 확인 필요"))
        self.assertEqual(secretary.period_tag(policy("2", "정책", label=None), TODAY), (False, "신청 기간 확인 필요"))
        self.assertEqual(secretary.period_tag(policy("3", "정책", biz_end=date(2027, 1, 1), label=None), TODAY), (False, "신청 기간 확인 필요"))
        self.assertEqual(secretary.period_tag(policy("4", "정책", label="상시"), TODAY), (False, ""))
        self.assertEqual(secretary.period_tag(policy("5", "정책", apply_end=date(2027, 1, 1), label="마감"), TODAY), (False, ""))

    def test_all_closed_still_offers_buttons(self):
        ps = [policy("1", "국가장학금 지원", apply_end=date(2026, 9, 9))]
        want = secretary.Request(want="서류", policy="국가장학금")
        with patch.object(secretary, "llm") as llm, patch.object(secretary, "load_titles", return_value=ps), \
                patch.object(secretary, "today_kst", return_value=TODAY):
            llm().with_structured_output().invoke.return_value = want
            r = last(secretary.talk("국가장학금 신청서", {}, None))
        self.assertIn("지난 신청 기록만 있어요. 누르면 새 공고가 나왔는지 찾아볼게요.", r["reply"])
        self.assertEqual(len(r["choices"]), 1)
        self.assertIn("지난 신청 2026.09.09까지", r["choices"][0]["label"])

    def test_open_after_five_closed_is_shown_in_last_slot(self):
        closed = [policy(str(i), "월세 지원", apply_end=date(2026, 9, 9)) for i in range(1, 6)]
        ps = closed + [
            policy("8", "월세 지원", apply_start=date(2027, 1, 1)),   # 시작 전
            policy("9", "월세 지원", label="마감"),                    # 확인 필요
            policy("6", "월세 지원", apply_end=date(2027, 1, 10)),     # 신청 가능이 가장 먼저
            policy("7", "월세 지원", apply_end=date(2027, 2, 10)),
        ]
        want = secretary.Request(want="서류", policy="월세 지원")
        with patch.object(secretary, "llm") as llm, patch.object(secretary, "load_titles", return_value=ps), \
                patch.object(secretary, "today_kst", return_value=TODAY):
            llm().with_structured_output().invoke.return_value = want
            r = last(secretary.talk("월세 지원 신청서", {}, None))
        self.assertNotIn("지난 신청 기록만 있어요", r["reply"])
        self.assertIn("어떤 정책인가요?", r["reply"])
        self.assertEqual([c["no"] for c in r["choices"]], ["1", "2", "3", "4", "6"])
        self.assertNotIn("지난 신청", r["choices"][-1]["label"])
        # 신청 가능이 없으면 확인 필요가 시작 전보다 먼저
        ps_no_open = closed + [
            policy("8", "월세 지원", apply_start=date(2027, 1, 1)),
            policy("9", "월세 지원", label="마감"),
        ]
        with patch.object(secretary, "llm") as llm, patch.object(secretary, "load_titles", return_value=ps_no_open), \
                patch.object(secretary, "today_kst", return_value=TODAY):
            llm().with_structured_output().invoke.return_value = want
            r2 = last(secretary.talk("월세 지원 신청서", {}, None))
        self.assertEqual([c["no"] for c in r2["choices"]], ["1", "2", "3", "4", "9"])
        self.assertIn("신청 기간 확인 필요", r2["choices"][-1]["label"])

    def test_intro_all_closed_multiple_asks_without_notice_promise(self):
        ps = [policy("1", "월세 지원", apply_end=date(2026, 9, 9)),
              policy("2", "월세 지원 사업", apply_end=date(2026, 8, 1))]
        want = secretary.Request(want="소개", policy="월세 지원")
        with patch.object(secretary, "llm") as llm, patch.object(secretary, "load_titles", return_value=ps), \
                patch.object(secretary, "today_kst", return_value=TODAY):
            llm().with_structured_output().invoke.return_value = want
            r = last(secretary.talk("월세 지원이 뭐야?", {}, None))
        self.assertEqual(r["reply"], "지난 신청 기록만 있어요. 어떤 정책인가요?")
        self.assertNotIn("새 공고가 나왔는지 찾아볼게요", r["reply"])
        self.assertEqual([(c["no"], c["want"]) for c in r["choices"]], [("1", "소개"), ("2", "소개")])

    def test_content_fallback_uses_params_and_orders_by_title_hits(self):
        calls = []

        def run(rows, want_kind="서류"):
            calls.clear()
            class FakeDB:
                def __enter__(self): return self
                def __exit__(self, *a): return None
                def execute(self, sql, params=None):
                    calls.append((sql, params))
                    return SimpleNamespace(fetchall=lambda: rows)
            want = secretary.Request(want=want_kind, policy="토익 응시료")
            with patch.object(secretary, "llm") as llm, patch.object(secretary, "load_titles", return_value=[]), \
                    patch.object(secretary.psycopg, "connect", return_value=FakeDB()), \
                    patch.object(secretary, "today_kst", return_value=TODAY):
                llm().with_structured_output().invoke.return_value = want
                return last(secretary.talk("토익 응시료", {"regionSido": "서울"}, None))

        # 제목에 낱말이 모두 든 정책이 있으면 보통 질문으로 묻는다
        r_full = run([
            ("2", "어학시험 지원", "서울시", ["서울"], None, None, None, None, "상시"),
            ("1", "토익 응시료 지원 사업", "서울시", ["서울"], None, None, None, None, "상시"),
        ])
        self.assertEqual(len(calls), 1)
        sql, params = calls[0]
        self.assertEqual(params, ("토익", "응시료"))
        self.assertIn("aply_prd_se_cd_nm", sql)
        self.assertNotIn("토익", sql)
        self.assertNotIn("응시료", sql)
        self.assertEqual(r_full["reply"], "어떤 정책인가요?")
        self.assertNotIn("이름에는 없지만", r_full["reply"])
        self.assertEqual([c["no"] for c in r_full["choices"]], ["1", "2"])   # 제목에 낱말이 더 많이 든 정책이 앞

        # 제목에 낱말이 일부만 든 결과는 본문 검색 안내 문구를 쓴다
        r_part = run([
            ("2", "어학시험 지원", "서울시", ["서울"], None, None, None, None, "상시"),
            ("1", "토익 시험 지원", "서울시", ["서울"], None, None, None, None, "상시"),
        ])
        self.assertIn("이름에는 없지만 내용에 ‘토익 응시료’이(가) 나오는 정책이에요.", r_part["reply"])
        self.assertEqual([c["no"] for c in r_part["choices"]], ["1", "2"])

        # 본문 검색에서 소개 요청이고 모두 끝났으면 새 공고 안내를 붙이지 않는다
        r_part_closed = run([
            ("1", "토익 시험 지원", "서울시", ["서울"], None, date(2026, 9, 9), None, None, "마감"),
        ], want_kind="소개")
        self.assertEqual(r_part_closed["reply"], "이름에는 없지만 내용에 ‘토익 응시료’이(가) 나오는 정책이에요. 지난 신청 기록만 있어요.")
        self.assertNotIn("새 공고가 나왔는지 찾아볼게요", r_part_closed["reply"])

    def test_content_fallback_skips_db_when_no_words_left(self):
        want = secretary.Request(want="서류", policy="서울시 청년 지원 사업")
        with patch.object(secretary, "llm") as llm, patch.object(secretary, "load_titles", return_value=[]), \
                patch.object(secretary.psycopg, "connect") as conn:
            llm().with_structured_output().invoke.return_value = want
            r = last(secretary.talk("서울시 청년 지원 사업 서류", {}, None))
        conn.assert_not_called()
        self.assertEqual(r["choices"], [])
        self.assertIn("비슷한 정책을 찾지 못했어요", r["reply"])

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

    def ask_intro(self, text, policies, docs=None, saved=None):
        p = {"title": "월세 지원", "org": "기관", "summary": "월세를 도와줘요", "support": "월 200,000원", "who": "", "how": "", "docs": docs, "urls": ["https://a.kr"]}
        with patch.object(secretary, "llm") as llm, patch.object(secretary, "get_docs") as find, \
                patch.object(secretary, "load_docs", return_value=saved), \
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
        self.assertEqual(r["choices"], [{"no": "1", "label": "신청 방법과 서류 확인하기", "want": "서류"}])
        self.assertIn("어떤 서류가 필요한지는 아직 몰라요", r["reply"])
        self.assertEqual(r["result"]["urls"], ["https://a.kr"])

    def test_introduce_tells_what_is_known_about_docs(self):
        now = datetime.now(timezone.utc)
        found = {"status": "찾음", "docs": [{"name": "신청서"}, {"name": "등본"}]}
        none = {"status": "서류필요없음", "docs": []}
        for docs, saved, say, label in (
                ("신청서 &middot; 동의서", None, "제출 서류: 신청서 · 동의서", "양식 찾기"),
                (" ", None, "아직 몰라요", "신청 방법과 서류 확인하기"),
                ("옛 글", (found, now), "제출 서류: 신청서, 등본", "양식 찾기"),
                ("신청서", (none, now), "따로 낼 서류가 없다고", "확인한 공고 보기"),
                (None, (none, now - timedelta(days=8)), "아직 몰라요", "신청 방법과 서류 확인하기"),   # 오래된 결과는 안 믿는다
                ("신청서", ({"status": "못찾음", "docs": []}, now), "제출 서류: 신청서", "양식 찾기")):
            with self.subTest(docs=docs, saved=saved):
                r = self.ask_intro("월세를 도와줘요.", [policy("1", "월세 지원")], docs, saved)
                self.assertIn(say, r["reply"])
                self.assertEqual(r["choices"][0]["label"], label)

    def test_made_up_number_is_dropped(self):
        r = self.ask_intro("월 30만원을 줘요.", [policy("1", "월세 지원")])
        self.assertNotIn("30만원", r["reply"])
        self.assertNotIn("3", self.shown)   # 지어낸 숫자는 잠깐이라도 보이면 안 된다
        self.assertIn("월 200,000원", r["reply"])

    def test_same_names_are_asked_first(self):
        r = self.ask_intro("", [policy("1", "월세 지원"), policy("2", "월세 지원")])
        self.assertEqual([(c["no"], c["want"]) for c in r["choices"]], [("1", "소개"), ("2", "소개")])

    def test_recommend_returns_benefits_flag_without_loading_titles(self):
        for asked in (secretary.Request(want="추천", policy=None), secretary.Request(want="추천", policy="청년 지원금")):
            with patch.object(secretary, "llm") as llm, patch.object(secretary, "load_titles") as titles, \
                    patch.object(secretary, "get_docs") as find:
                llm().with_structured_output().invoke.return_value = asked
                r = last(secretary.talk("나한테 맞는 지원금 보여줘", {}, None))
            titles.assert_not_called()
            find.assert_not_called()
            self.assertEqual(r, {"reply": "프로필에 맞는 지원금을 모아 볼게요.", "choices": [], "result": None, "benefits": True})

    def test_other_returns_help_without_benefits_flag(self):
        with patch.object(secretary, "llm") as llm, patch.object(secretary, "load_titles") as titles:
            llm().with_structured_output().invoke.return_value = secretary.Request(want="그밖", policy=None)
            r = last(secretary.talk("안녕", {}, None))
        titles.assert_not_called()
        self.assertIn("나한테 맞는 지원금 보여줘", r["reply"])
        self.assertNotIn("benefits", r)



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
