"""마감 알림 메일 시험 (인터넷·DB 없이, 메일은 안 보냄). 실행: .venv/bin/python -m unittest discover tests"""
import asyncio
import contextlib
import io
import os
import unittest
from datetime import date
from unittest.mock import MagicMock, patch

from mcp import Client

from app.mail import remind, server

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

    def test_자료에_없는_줄은_뺀다(self):
        mail = remind.letter({**ROW, "pay_amount": None, "form_docs": None, "lclsf_nm": None, "region_sido": None, "made": None}, TODAY)
        self.assertEqual((mail["label"], list(mail["rows"])), ("정책", ["내 진행 상황"]))
        self.assertIn("쓰기 전", mail["rows"]["내 진행 상황"])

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
        self.assertEqual(db.execute.call_args.args[1], {"alert_id": 9})

    def test_한_통이_실패해도_나머지는_보낸다(self):
        self.gmail.send_message.side_effect = [OSError, None]
        self.assertEqual(self.send([ROW, ROW]), 1)
        self.assertEqual(self.gmail.send_message.call_count, 2)

    def test_도구는_받는_주소를_받지_않는다(self):
        async def tools():
            async with Client(server.mcp) as mcp:
                return (await mcp.list_tools()).tools
        tool, = asyncio.run(tools())
        self.assertEqual((tool.name, set(tool.input_schema["properties"])), ("send_mail", {"user_id", "subject", "hello", "intro", "label", "title", "due", "rows", "links", "notes"}))

    def test_이상한_링크는_막는다(self):
        with self.assertRaises(server.ToolError):
            server.build("a@b.c", "a@b.c", "제목", "인사", "안내", "", "공고", "", {}, {"열기": "javascript:alert(1)"}, [])

    def test_마감_말(self):
        for due, word in ((TODAY, "오늘 마감"), (date(2027, 1, 1), "마감 1일 전"), (date(2026, 12, 1), "마감이 지났어요"), (None, "마감일을 확인")):
            self.assertIn(word, remind.letter({**ROW, "due": due}, TODAY)["subject"])


if __name__ == "__main__":
    unittest.main()
