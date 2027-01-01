"""마감·새 공고 알림 메일 시험 (인터넷·DB 없이, 메일은 안 보냄). 실행: .venv/bin/python -m unittest discover -s tests"""
import asyncio
import contextlib
import io
import os
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from mcp import Client

from app.mail import news, remind, server

TODAY = date(2026, 12, 31)
ROW = {"thread_id": 7, "user_id": 3, "item_id": "policy:1", "title": "청년 <월세>\n지원", "url": "https://www.seoul.go.kr/1", "due": date(2027, 1, 3),
       "region_sido": ["서울"], "category": "정책", "lclsf_nm": ["주거"], "pay_amount": "월 20만원", "status": "OPEN", "made": ["FORM", "DRAFT"], "docs": None,
       "form_docs": [{"name": "통장 사본", "need": "선택"}, {"name": "신청서", "need": "필수"}, {"name": "계약서", "need": "필수"}, {"name": "이체 내역", "need": "필수"}]}
ENV = {"GMAIL_ADDRESS": "team@gmail.com", "GMAIL_APP_PASSWORD": "aaaa bbbb", "MAIL_TO": "me@example.com"}


class Mail(unittest.TestCase):
    def setUp(self):
        self.smtp = MagicMock()
        self.gmail = self.smtp.return_value.__enter__.return_value
        for p in (patch.object(server.smtplib, "SMTP_SSL", self.smtp), patch.dict(os.environ, ENV),
                  patch.object(server, "member_email", lambda user_id: f"member{user_id}@example.com")):
            p.start()
            self.addCleanup(p.stop)

    def send(self, rows, log=False, db=None):
        with contextlib.redirect_stdout(io.StringIO()) as self.out:
            return asyncio.run(remind.send_all(rows, TODAY, db or MagicMock(), log, server.mcp))

    def sent(self):
        return [c.args[0] for c in self.gmail.send_message.call_args_list]

    def test_시험_주소가_있으면_회원에게_가지_않는다(self):
        self.assertEqual(self.send([ROW]), 0)
        mail, = self.sent()
        self.assertEqual(mail["To"], "me@example.com")
        self.assertEqual(mail["Subject"], "[몽땅 비서] 청년 <월세> 지원 마감 3일 전이에요")
        self.gmail.login.assert_called_once_with("team@gmail.com", "aaaabbbb")
        html = mail.get_body(("html",)).get_content()
        self.assertIn("청년 &lt;월세&gt; 지원", html)
        self.assertIn("/ai/thread.html#7", html)
        for word in ("서울시 · 주거", "1. 3 (일) 마감 · D-3", "월 20만원", "신청서<br>계약서<br>이체 내역<br>외 1개", "신청서 초안 저장됨", "cid:mongttang"):
            self.assertIn(word, html)
        self.assertEqual([p["Content-ID"] for p in mail.walk() if p.get_content_type() == "image/png"], ["<mongttang>"])

    def test_카드_한_장_메일은_예전과_같은_모양(self):
        data = remind.letter(ROW, TODAY)
        mail = server.build("team@gmail.com", "me@example.com", data["subject"], data["hello"], data["intro"], data["cards"], data["notes"])
        plain = mail.get_body(("plain",)).get_content()
        html = mail.get_body(("html",)).get_content()
        self.assertTrue(plain.startswith("청년님,\n관심 공고의 마감이 다가와요\n\n안녕하세요 청년님, 몽땅 비서예요."))
        self.assertIn("서울시 · 주거\n청년 <월세> 지원\n1. 3 (일) 마감 · D-3\n\n지원 내용: 월 20만원", plain)
        # 카드 색·간격과 버튼 자리(카드 div 밖 바로 아래, 첫 버튼만 파란색)
        self.assertIn('background:#f4f6fc;padding:56px 12px', html)
        self.assertIn('margin:36px 0;background:#f7f8fa;border:1px solid #e3e5ea;border-radius:12px;padding:30px 22px', html)
        self.assertIn('margin-top:12px;font-size:15px;font-weight:bold;color:#d64545', html)
        self.assertIn('background:#4a66dc;color:#ffffff">신청서 이어 쓰기</a><a href="https://www.seoul.go.kr/1"', html)
        self.assertIn('background:#ffffff;color:#4a66dc">공고 원문 보기</a>', html)
        self.assertLess(html.index("</div>\n<a href="), html.index("공고 원문 보기"))

    def test_자료에_없는_줄은_뺀다(self):
        mail = remind.letter({**ROW, "pay_amount": None, "form_docs": None, "lclsf_nm": None, "region_sido": None, "made": None}, TODAY)
        card = mail["cards"][0]
        self.assertEqual((card["label"], list(card["rows"])), ("정책", ["내 진행 상황"]))
        self.assertIn("쓰기 전", card["rows"]["내 진행 상황"])

    def test_회원이라고_적어야_회원에게_간다(self):
        with patch.dict(os.environ, {"MAIL_TO": "회원"}):
            self.send([ROW])
        self.assertEqual(self.sent()[0]["To"], "member3@example.com")

    def test_받을_곳을_안_정했으면_안_보낸다(self):
        with patch.dict(os.environ, {"MAIL_TO": ""}):
            self.assertEqual(self.send([ROW]), 1)
        self.assertEqual(self.sent(), [])
        self.assertIn("MAIL_TO", self.out.getvalue())

    def test_이미_보낸_것은_건너뛰고_실패한_것은_적어_둔다(self):
        db = MagicMock()
        db.execute.return_value.fetchone.side_effect = [None, {"alert_id": 9}]
        self.gmail.send_message.side_effect = OSError
        self.assertEqual(self.send([ROW, {**ROW, "thread_id": 8}], True, db), 1)
        self.assertEqual(self.gmail.send_message.call_count, 1)
        self.assertIn("FAILED", db.execute.call_args.args[0])
        self.assertEqual(db.execute.call_args.args[1], ([9],))

    def test_한_통이_실패해도_나머지는_보낸다(self):
        self.gmail.send_message.side_effect = [OSError, None]
        self.assertEqual(self.send([ROW, ROW]), 1)
        self.assertEqual(self.gmail.send_message.call_count, 2)

    def test_글을_쓰다_오류가_나도_실패로_적고_다음_사람에게_보낸다(self):
        db = MagicMock()
        db.execute.return_value.fetchone.side_effect = [{"alert_id": 1}, {"alert_id": 2}]
        self.assertEqual(self.send([{**ROW, "form_docs": [None]}, ROW], True, db), 1)
        self.assertEqual(self.gmail.send_message.call_count, 1)
        self.assertEqual([c.args[1] for c in db.execute.call_args_list if "set status = 'FAILED'" in c.args[0]], [([1],)])

    def test_도구는_받는_주소를_받지_않고_카드_모양이_스키마에_드러난다(self):
        async def tools():
            async with Client(server.mcp) as mcp:
                return (await mcp.list_tools()).tools
        tool, = asyncio.run(tools())
        self.assertEqual((tool.name, set(tool.input_schema["properties"])),
                         ("send_mail", {"user_id", "subject", "hello", "intro", "cards", "notes"}))
        self.assertEqual(set(tool.input_schema["$defs"]["Card"]["properties"]),
                         {"label", "title", "due", "rows", "links"})

    def test_이상한_링크는_막는다(self):
        good = {"label": "", "title": "공고", "due": "", "rows": {}, "links": {"열기": "https://seoul.go.kr"}}
        bad = {"label": "", "title": "공고", "due": "", "rows": {}, "links": {"열기": "javascript:alert(1)"}}
        with self.assertRaises(server.ToolError):
            server.build("a@b.c", "a@b.c", "제목", "인사", "안내", [bad], [])
        with self.assertRaises(server.ToolError):
            server.build("a@b.c", "a@b.c", "제목", "인사", "안내", [good, bad], [])

    def test_마감_말(self):
        for due, word in ((TODAY, "오늘 마감"), (date(2027, 1, 1), "마감 1일 전"), (date(2026, 12, 1), "마감이 지났어요"), (None, "마감일을 확인")):
            self.assertIn(word, remind.letter({**ROW, "due": due}, TODAY)["subject"])


class NewsMatchingAndSend(unittest.TestCase):
    def setUp(self):
        self.smtp = MagicMock()
        self.gmail = self.smtp.return_value.__enter__.return_value
        for p in (patch.object(server.smtplib, "SMTP_SSL", self.smtp), patch.dict(os.environ, ENV),
                  patch.object(server, "member_email", lambda user_id: f"member{user_id}@example.com")):
            p.start()
            self.addCleanup(p.stop)

    def _item(self, iid="policy:1", **kw):
        base = {"item_id": iid, "source": "policy", "category": "정책", "title": f"공고 {iid}",
                "url": "https://www.seoul.go.kr/p", "region_sido": ["서울"], "region_gu": [],
                "age_min": 19, "age_max": 34, "apply_start": None, "apply_end": date(2027, 1, 25),
                "always_open": False, "is_active": True, "lclsf_nm": ["일자리"], "mclsf_nm": [],
                "pay_amount": None, "biz_prd_end_ymd": None, "pblanc_id": None}
        return {**base, **kw}

    def test_분야_맞추기_표(self):
        cases = [
            ({"source": "housing_rent"}, {"주거"}),
            ({"source": "housing_sale"}, {"주거"}),
            ({"source": "policy", "lclsf_nm": ["일자리"]}, {"일자리"}),
            ({"source": "policy", "lclsf_nm": ["주거"]}, {"주거"}),
            ({"source": "policy", "lclsf_nm": ["교육"]}, {"교육·훈련"}),
            ({"source": "policy", "lclsf_nm": ["참여권리"]}, {"참여·교류"}),
            ({"source": "policy", "lclsf_nm": ["복지문화"], "mclsf_nm": ["문화활동"]}, {"문화"}),
            ({"source": "policy", "lclsf_nm": ["복지문화"], "mclsf_nm": ["취약계층 및 금융지원"]}, {"금융·복지"}),
            ({"source": "policy", "lclsf_nm": ["복지문화"], "mclsf_nm": ["문화활동", "금융지원"]}, {"문화", "금융·복지"}),
            ({"source": "policy", "lclsf_nm": ["복지문화"], "mclsf_nm": ["예술지원", "건강"]}, {"문화", "금융·복지"}),
            ({"source": "policy", "lclsf_nm": ["금융"], "mclsf_nm": []}, {"금융·복지"}),
        ]
        for item, want in cases:
            with self.subTest(item):
                self.assertEqual(news.item_fields(item), want)

    def test_지역_맞추기_표(self):
        cases = [
            ({"region_sido": "서울", "region_gu": "마포구"}, {"region_sido": ["전국"], "region_gu": []}, True),
            ({"region_sido": None, "region_gu": None}, {"region_sido": ["전국"], "region_gu": []}, True),
            ({"region_sido": None, "region_gu": None}, {"region_sido": ["서울"], "region_gu": []}, False),
            ({"region_sido": "서울", "region_gu": "마포구"}, {"region_sido": ["서울"], "region_gu": []}, True),
            ({"region_sido": "서울", "region_gu": "마포구"}, {"region_sido": ["서울"], "region_gu": ["강남구"]}, False),
            ({"region_sido": "서울", "region_gu": "강남구"}, {"region_sido": ["서울"], "region_gu": ["강남구"]}, True),
            ({"region_sido": "서울", "region_gu": None}, {"region_sido": ["서울"], "region_gu": ["강남구"]}, True),
            ({"region_sido": "서울", "region_gu": "마포구"}, {"region_sido": ["경기"], "region_gu": []}, False),
        ]
        for user, item, want in cases:
            with self.subTest((user, item)):
                self.assertEqual(news.match_region(user, item), want)

    def test_나이_맞추기_표(self):
        today = date(2027, 1, 15)
        cases = [
            (date(2008, 1, 15), 19, 34, True),    # 생일 당일 만 19세
            (date(2008, 1, 16), 19, 34, False),   # 생일 전날 만 18세
            (date(1992, 1, 16), 19, 34, True),    # 생일 전날 만 34세
            (date(1992, 1, 15), 19, 34, False),   # 생일 당일 만 35세
            (None, 19, 34, True),
            (date(1980, 1, 1), None, None, True),
            (date(1980, 1, 1), 19, None, True),
            (date(2012, 1, 1), None, 34, True),
        ]
        for birth, lo, hi, want in cases:
            with self.subTest((birth, lo, hi)):
                self.assertEqual(news.match_age({"birth_date": birth}, {"age_min": lo, "age_max": hi}, today), want)

    def test_비활성이나_기간_지난_공고는_제외한다(self):
        today = date(2027, 1, 15)
        cases = [
            (self._item(apply_end=date(2027, 1, 14)), False),
            (self._item(apply_end=None, biz_prd_end_ymd=date(2027, 1, 14)), False),
            (self._item(apply_end=None, biz_prd_end_ymd=date(2027, 1, 15)), True),
            (self._item(apply_end=None, biz_prd_end_ymd=None), True),
            (self._item(source="housing_rent", apply_end=date(2027, 1, 14)), False),
            (self._item(source="housing_rent", apply_end=date(2027, 1, 15)), True),
            (self._item(source="housing_sale", apply_end=None), True),
            (self._item(is_active=False), False),
        ]
        for item, want in cases:
            with self.subTest(item):
                self.assertEqual(news.is_open(item, today), want)

    def test_7개면_카드_5개와_추가_2개_그리고_7개_모두_기록(self):
        today = date(2027, 1, 15)
        items = [
            self._item("policy:undated", apply_end=None, always_open=True),
            self._item("policy:d5", apply_end=date(2027, 1, 25), pay_amount="월 30만원"),
            self._item("policy:d1", apply_start=date(2027, 1, 20), apply_end=date(2027, 1, 18), url="not-http"),
            self._item("policy:d2", apply_end=date(2027, 1, 19)),
            self._item("policy:d3", apply_end=date(2027, 1, 21)),
            self._item("policy:d4", apply_end=date(2027, 1, 22)),
            self._item("policy:d6", apply_end=date(2027, 1, 30)),
        ]
        user = {"user_id": 5, "birth_date": date(2000, 1, 1), "region_sido": "서울", "region_gu": "마포구", "interests": ["일자리"]}
        batches = news.build_batches([user], items, {i["item_id"] for i in items}, [], set(), today)
        self.assertEqual(len(batches), 1)
        uid, ordered = batches[0]
        self.assertEqual([i["item_id"] for i in ordered],
                         ["policy:d1", "policy:d2", "policy:d3", "policy:d4", "policy:d5", "policy:d6", "policy:undated"])
        mail_data = news.letter(uid, ordered, today)
        self.assertEqual(mail_data["subject"], "[몽땅 비서] 관심 분야에 새 공고 7개가 올라왔어요")
        self.assertEqual(len(mail_data["cards"]), 5)
        self.assertIn("이 밖에 2개가 더 있어요", mail_data["intro"])
        self.assertEqual(mail_data["notes"], remind.NOTES)
        self.assertEqual(mail_data["cards"][0]["due"], "1. 20 (수)부터 신청")
        self.assertEqual(mail_data["cards"][0]["links"], {})   # http 아닌 링크는 버튼 생략
        self.assertEqual(mail_data["cards"][4]["rows"], {"지원 내용": "월 30만원"})
        self.assertEqual(mail_data["cards"][1]["rows"], {})    # pay_amount 없으면 생략

        # 실제 발송 모드: 7건 모두 CLAIM, 실패 시 7건 모두 FAILED
        db = MagicMock()
        db.execute.return_value.fetchone.side_effect = [{"alert_id": n} for n in range(101, 108)]
        self.gmail.send_message.side_effect = OSError
        with patch.dict(os.environ, {"MAIL_TO": "회원"}), contextlib.redirect_stdout(io.StringIO()):
            failed = asyncio.run(news.send_all(batches, today, db, True, server.mcp))
        self.assertEqual(failed, 1)
        claim_calls = [c for c in db.execute.call_args_list if "insert into alert_log" in c.args[0]]
        self.assertEqual(len(claim_calls), 7)
        self.assertIn("FAILED", db.execute.call_args.args[0])
        self.assertEqual(db.execute.call_args.args[1], ([101, 102, 103, 104, 105, 106, 107],))

    def test_시험_주소에서는_기록하지_않는다(self):
        today = date(2027, 1, 15)
        db = MagicMock()
        batches = [(5, [self._item("policy:1")])]
        with contextlib.redirect_stdout(io.StringIO()):
            failed = asyncio.run(news.send_all(batches, today, db, False, server.mcp))
        self.assertEqual(failed, 0)
        db.execute.assert_not_called()
        sent = self.gmail.send_message.call_args.args[0]
        self.assertEqual(sent["To"], "me@example.com")

    def test_어제_실패한_공고_재시도와_당일_새_공고_추가_발송(self):
        self.assertFalse(hasattr(news, "SENT_TODAY"))
        today = date(2027, 1, 15)
        u1 = {"user_id": 1, "birth_date": None, "region_sido": "서울", "region_gu": None, "interests": ["일자리"]}
        u2 = {"user_id": 2, "birth_date": None, "region_sido": "서울", "region_gu": None, "interests": ["일자리"]}
        items = [
            self._item("policy:fresh"),
            self._item("policy:old_fail"),
            self._item("policy:already_today"),
        ]
        # 회원 1이 오늘 이미 policy:already_today를 받았어도 새 공고(fresh)와 실패 공고(old_fail)는 다시 보낸다
        batches = news.build_batches(
            [u1, u2], items,
            fresh_ids={"policy:fresh", "policy:already_today"},
            retry_pairs=[(1, "policy:old_fail")],
            already_sent={(1, "policy:already_today")},
            today=today,
        )
        by_user = {uid: [i["item_id"] for i in lst] for uid, lst in batches}
        self.assertEqual(by_user[1], ["policy:fresh", "policy:old_fail"])
        self.assertEqual(by_user[2], ["policy:already_today", "policy:fresh"])

    def test_정책_사업종료일_정렬과_신청마감일_없는_카드_문구(self):
        today = date(2027, 1, 15)
        user = {"user_id": 1, "birth_date": None, "region_sido": "서울", "region_gu": None, "interests": ["일자리"]}
        items = [
            self._item("policy:none", apply_end=None, biz_prd_end_ymd=None),
            self._item("policy:apply20", apply_end=date(2027, 1, 20), biz_prd_end_ymd=date(2027, 12, 31)),
            self._item("policy:biz18", apply_end=None, biz_prd_end_ymd=date(2027, 1, 18)),
            self._item("policy:always", apply_end=None, biz_prd_end_ymd=date(2027, 1, 19), always_open=True),
        ]
        _, ordered = news.build_batches([user], items, {i["item_id"] for i in items}, [], set(), today)[0]
        self.assertEqual([i["item_id"] for i in ordered],
                         ["policy:biz18", "policy:always", "policy:apply20", "policy:none"])
        cards = {c["title"]: c["due"] for c in news.letter(1, ordered, today)["cards"]}
        self.assertEqual(cards["공고 policy:biz18"], "신청 기간은 공고에서 확인해 주세요")
        self.assertEqual(cards["공고 policy:always"], "상시 신청")
        self.assertEqual(cards["공고 policy:apply20"], "1. 20 (수) 마감 · D-5")
        self.assertEqual(cards["공고 policy:none"], "신청 기간은 공고에서 확인해 주세요")

    def test_주거_공고_묶기_임대분양_구분_5장초과_전체_item_id_기록(self):
        today = date(2027, 1, 15)
        self.assertIn("pblanc_id", news.ITEMS)
        user = {"user_id": 7, "birth_date": None, "region_sido": "서울", "region_gu": None, "interests": ["주거"]}
        # 같은 임대 공고(P1) 3개 단지 + 같은 번호의 분양 공고(P1) 1개 + pblanc_id 없는 공고 2개 + 다른 임대 3개 = 9행 / 7묶음
        items = [
            self._item("housing_rent:1a", source="housing_rent", category="주거", pblanc_id="P1", apply_end=date(2027, 1, 16)),
            self._item("housing_rent:1b", source="housing_rent", category="주거", pblanc_id="P1", apply_end=date(2027, 1, 16)),
            self._item("housing_rent:1c", source="housing_rent", category="주거", pblanc_id="P1", apply_end=date(2027, 1, 16)),
            self._item("housing_sale:1", source="housing_sale", category="주거", pblanc_id="P1", apply_end=date(2027, 1, 17)),
            self._item("housing_rent:no1", source="housing_rent", category="주거", pblanc_id=None, apply_end=date(2027, 1, 18)),
            self._item("housing_rent:no2", source="housing_rent", category="주거", pblanc_id="", apply_end=date(2027, 1, 19)),
            self._item("housing_rent:2", source="housing_rent", category="주거", pblanc_id="P2", apply_end=date(2027, 1, 20)),
            self._item("housing_rent:3", source="housing_rent", category="주거", pblanc_id="P3", apply_end=date(2027, 1, 21)),
            self._item("housing_rent:4", source="housing_rent", category="주거", pblanc_id="P4", apply_end=date(2027, 1, 22)),
        ]
        batches = news.build_batches([user], items, {i["item_id"] for i in items}, [], set(), today)
        uid, matched = batches[0]
        self.assertEqual(len(matched), 9)   # 기록 전에는 9개 모두 유지
        mail_data = news.letter(uid, matched, today)
        self.assertEqual(mail_data["subject"], "[몽땅 비서] 관심 분야에 새 공고 7개가 올라왔어요")
        self.assertEqual(len(mail_data["cards"]), 5)
        self.assertIn("이 밖에 2개가 더 있어요", mail_data["intro"])
        # 첫 2장은 임대 P1 1장 + 분양 P1 1장 (서로 구분됨)
        self.assertEqual([c["title"] for c in mail_data["cards"][:4]],
                         ["공고 housing_rent:1a", "공고 housing_sale:1", "공고 housing_rent:no1", "공고 housing_rent:no2"])

        db = MagicMock()
        db.execute.return_value.fetchone.side_effect = [{"alert_id": n} for n in range(1, 10)]
        with patch.dict(os.environ, {"MAIL_TO": "회원"}), contextlib.redirect_stdout(io.StringIO()) as out:
            failed = asyncio.run(news.send_all(batches, today, db, True, server.mcp))
        self.assertEqual(failed, 0)
        claimed_ids = [c.args[1]["item_id"] for c in db.execute.call_args_list if "insert into alert_log" in c.args[0]]
        self.assertEqual(len(claimed_ids), 9)   # 묶인 3개 단지 포함 9건 모두 기록
        self.assertEqual(set(claimed_ids), {i["item_id"] for i in items})
        self.assertIn("보냄 (7개)", out.getvalue())

    def test_30일_경계_재알림과_DEADLINE_규칙_유지(self):
        # SQL 조건 일치 확인: 조회는 >=, CLAIM은 < (그리고 NEW만)
        self.assertIn("sent_at >= now() - interval '30 days'", news.ALREADY_SENT)
        self.assertIn("alert_log.status = 'FAILED'", remind.CLAIM)
        self.assertIn("alert_log.alert_type = 'NEW' and alert_log.status = 'SENT' and alert_log.sent_at < now() - interval '30 days'",
                      remind.CLAIM)

        # 가짜 DB로 29일·30일·31일 경계, 오래된 비후보 제외, DEADLINE 규칙 유지 검증
        now = datetime(2027, 1, 15, 9, 0, tzinfo=timezone.utc)
        today = date(2027, 1, 15)
        cutoff = now - timedelta(days=30)
        logs = {
            (1, "policy:d29", "NEW"): {"alert_id": 1, "status": "SENT", "sent_at": now - timedelta(days=29)},
            (1, "policy:d30", "NEW"): {"alert_id": 2, "status": "SENT", "sent_at": now - timedelta(days=30)},
            (1, "policy:d31", "NEW"): {"alert_id": 3, "status": "SENT", "sent_at": now - timedelta(days=31)},
            (1, "policy:old_not_fresh", "NEW"): {"alert_id": 4, "status": "SENT", "sent_at": now - timedelta(days=40)},
            (1, "policy:dead60", "DEADLINE"): {"alert_id": 5, "status": "SENT", "sent_at": now - timedelta(days=60)},
            (1, "policy:dead_fail", "DEADLINE"): {"alert_id": 6, "status": "FAILED", "sent_at": now - timedelta(days=1)},
        }
        items = [self._item(f"policy:{k}") for k in ("d29", "d30", "d31", "old_not_fresh")]
        user = {"user_id": 1, "birth_date": None, "region_sido": "서울", "region_gu": None, "interests": ["일자리"]}

        class FakeAlertDB:
            def execute(self, sql, params=None):
                res = MagicMock()
                if sql is news.TODAY_RUNS:
                    res.fetchall.return_value = [{"message": '{"new": [], "reopened": ["policy:d29", "policy:d30", "policy:d31"]}'}]
                elif sql is news.FAILED_LOGS:
                    res.fetchall.return_value = []
                elif sql is news.ALREADY_SENT:
                    ids = set(params["ids"])
                    res.fetchall.return_value = [
                        {"user_id": u, "item_id": i} for (u, i, t), row in logs.items()
                        if t == "NEW" and row["status"] == "SENT" and i in ids and row["sent_at"] >= cutoff
                    ]
                elif sql is news.USERS:
                    res.fetchall.return_value = [user]
                elif sql is news.ITEMS:
                    ids = set(params["ids"])
                    res.fetchall.return_value = [it for it in items if it["item_id"] in ids]
                elif sql is remind.CLAIM:
                    key = (params["user_id"], params["item_id"], params["alert_type"])
                    cur = logs.get(key)
                    if cur is None:
                        logs[key] = {"alert_id": len(logs) + 1, "status": "SENT", "sent_at": now}
                        res.fetchone.return_value = {"alert_id": logs[key]["alert_id"]}
                    elif cur["status"] == "FAILED" or (key[2] == "NEW" and cur["status"] == "SENT" and cur["sent_at"] < cutoff):
                        cur["status"], cur["sent_at"] = "SENT", now
                        res.fetchone.return_value = {"alert_id": cur["alert_id"]}
                    else:
                        res.fetchone.return_value = None
                return res

            def commit(self):
                pass

        db = FakeAlertDB()
        batches = news.load_batches(db, today)
        self.assertEqual([(u, [i["item_id"] for i in lst]) for u, lst in batches], [(1, ["policy:d31"])])
        # CLAIM 직접 검증: 29일·30일 차단, 31일 재획득, DEADLINE SENT는 60일 지나도 차단, DEADLINE FAILED는 재획득
        self.assertEqual(remind.claim(db, 1, ["policy:d29", "policy:d30", "policy:d31"], "NEW"), [("policy:d31", 3)])
        self.assertEqual(remind.claim(db, 1, ["policy:dead60", "policy:dead_fail"], "DEADLINE"), [("policy:dead_fail", 6)])


if __name__ == "__main__":
    unittest.main()
