"""양식 읽기 시험. LLM은 부르지 않는다. 실행: python -m unittest discover tests"""
import io
import logging
import unittest
import zipfile
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.threads import extract, forms, llm

KEY = {"X-Internal-Key": "test-key"}
USAGE = llm.Usage(model="m", inputTokens=1, outputTokens=1, latencyMs=1)


def hwpx(*cells: str) -> bytes:
    """칸이 한 줄에 놓인 표가 있는 작은 HWPX"""
    tcs = "".join(f'<tc><p><t>{c}</t></p><cellAddr colAddr="{i}" rowAddr="0"/></tc>' for i, c in enumerate(cells))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Contents/section0.xml", f"<sec>{tcs}</sec>")
    return buf.getvalue()


FORM = hwpx("성명", "주민등록번호", "신청 사유(500자 이내)", "현재 주거 상황과 옮겨야 하는 사유를 구체적으로 적어 주세요",
            "제출 서류: 주민등록표등본 1부를 반드시 제출해야 합니다", "서명 또는 인")


def cell(name, kind, **more):
    base = dict(서식="신청서", 이름=name, 종류=kind, 분량=None, 안내=None, 항목=None, 쓰는_때="항상", 조건=None, 참고=[],
                누구="신청자", 공통=None)
    return forms.칸(**(base | more))


RESULT = forms.Extraction(
    공고=forms.공고정보(이름="공고", 목적=None, 접수_시작=None, 접수_끝=None, 신청_방법=[], 서류제출_시작=None, 서류제출_끝=None),
    신청_유형=["대학생", "신혼부부"],
    필요_서류=[
        forms.서류(이름="등본", 구분="필수", 해당_조건=None, 서식_파일="파일1.hwpx", 유형=[], 근거="주민등록표등본 1부를 반드시 제출"),
        forms.서류(이름="초본", 구분="필수", 해당_조건=None, 서식_파일=None, 유형=["대학생"], 근거="원문에 없는 말")],
    서식_목록=[forms.서식정보(이름="신청서", 누가=None, 유형=[])],
    작성할_칸=[
        cell("성명", "기본정보"), cell("주민등록 번호", "기본정보"), cell("서명", "서명"),
        cell("신청 사유", "서술", 분량="500자 이내", 안내="현재 주거 상황과 옮겨야 하는 사유", 참고=["지어낸 참고"])],
    심사_기준=["지어낸 기준"])


class FormsTest(unittest.TestCase):
    def setUp(self):
        for p in (patch.object(config, "AI_INTERNAL_KEY", "test-key"),
                  patch.object(llm, "ask", side_effect=lambda *a: (RESULT, USAGE))):
            p.start()
            self.addCleanup(p.stop)
        self.web = TestClient(app)

    def send(self, *files, headers=KEY):
        return self.web.post("/internal/ai/forms/parse", files=[("files", f) for f in files], headers=headers)

    def test_항목을_나누고_원문과_대조한다(self):
        r = self.send(("신청서.hwpx", FORM))
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual([f["fillBy"] for f in body["fields"]], ["USER", "SELF", "SELF", "AI"])
        self.assertEqual([d["verified"] for d in body["documents"]], [True, False])
        reason = body["fields"][3]
        self.assertEqual((reason["maxLength"], reason["notes"]), (500, []))
        self.assertTrue(reason["guide"])
        self.assertEqual(body["criteria"], [])

    def test_본인_칸만_받고_유형은_목록에_있는_것만(self):
        cells = [cell("성명", "기본정보", 공통="성명"), cell("수임인 성명", "기본정보", 누구="다른 사람", 공통="성명"),
                 cell("년 월 일", "작성일"), cell("제품 사진", "사진"), cell("창업일", "기본정보")]
        docs = [forms.서류(이름=str(t), 구분=need, 해당_조건=None, 서식_파일=None, 유형=t, 근거="") for need, t in
                (("해당자", ["대학 생"]), ("해당자", ["대학생", "신혼부부"]), ("해당자", ["없는 유형"]), ("필수", ["대학생"]))]
        llm.ask.side_effect = lambda *a: (RESULT.model_copy(update={"작성할_칸": cells, "필요_서류": docs}), USAGE)
        body = self.send(("신청서.hwpx", FORM)).json()
        self.assertEqual([(f["fillBy"], f["common"]) for f in body["fields"]],
                         [("USER", "성명"), ("SELF", None), ("SELF", None), ("SELF", None), ("USER", None)])
        self.assertEqual([d["types"] for d in body["documents"]], [["대학생"], [], [], []])
        self.assertEqual(body["applicantTypes"], ["대학생", "신혼부부"])

    def test_비밀값이_틀리면_막는다(self):
        self.assertEqual(self.send(("신청서.hwpx", FORM), headers={}).status_code, 401)
        llm.ask.assert_not_called()

    def test_파일_이름은_AI에_보내지_않고_결과에는_되돌린다(self):
        r = self.send(("신청서_홍길동.hwpx", FORM))
        self.assertNotIn("홍길동", str(llm.ask.call_args))
        self.assertIn("파일1.hwpx", llm.ask.call_args.args[1])
        self.assertEqual([d["formFile"] for d in r.json()["documents"]], ["신청서_홍길동.hwpx", None])

    def test_글자를_꺼내다_시간을_다_쓰면_AI를_부르지_않는다(self):
        with patch.object(forms, "TIMEOUT", forms.LLM_NEEDS - 1):
            r = self.send(("신청서.hwpx", FORM))
        self.assertEqual((r.status_code, r.json()["detail"]["code"]), (400, "INVALID_INPUT"))
        llm.ask.assert_not_called()

    def test_못_읽는_파일은_빼고_진행한다(self):
        r = self.send(("신청서.hwpx", FORM), ("깨짐.hwp", b"xx"), ("사진.png", b"xx"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual([s["file"] for s in r.json()["skipped"]], ["깨짐.hwp", "사진.png"])

    def test_모두_못_읽으면_안내한다(self):
        for name, data in (("깨짐.hwp", b"xx"), ("깨짐.pdf", b"xx"), ("pdf", b"xx"), ("a.docx", b"PK"), ("빈.hwpx", hwpx("짧음"))):
            with self.subTest(name):
                r = self.send((name, data))
                self.assertEqual((r.status_code, r.json()["detail"]["code"]), (415, "UNSUPPORTED_FILE"))
        llm.ask.assert_not_called()

    def test_LLM이_실패하면_502(self):
        with patch.object(llm, "ask", side_effect=llm.LlmError("x")):
            self.assertEqual(self.send(("신청서.hwpx", FORM)).status_code, 502)

    def test_풀었을_때_너무_큰_파일은_거절한다(self):
        with patch.object(extract, "MAX_UNPACKED", 100), self.assertRaises(extract.FormError):
            extract.read("a.hwpx", FORM)

    def test_표의_한_줄을_모은다(self):
        self.assertIn("# 성명 | 주민등록번호 | 신청 사유", extract.view(extract.read("a.hwpx", FORM)))


class LlmTest(unittest.TestCase):
    def test_답_모양의_이름은_영어(self):
        self.assertRegex(forms.Extraction.__name__, r"^[a-zA-Z0-9_-]+$")

    def test_민감한_번호를_가린다(self):
        out = llm.mask("900101-1234567 / 계좌번호: 국민은행 123456-78-901234 / 신한은행 110-123-456789 / 카카오뱅크 2026-12-26 / 010-1234-5678 / a@example.com")
        for secret in ("1234567", "901234", "456789", "5678", "a@example.com"):
            self.assertNotIn(secret, out)
        self.assertIn("2026-12-26", out)
        for account in ("계좌번호:\n123456-78-901234", "계좌번호 1234-56-78-901234", "농협은행 2026-12-26-123456"):
            with self.subTest(account):
                self.assertIn("[계좌번호 가림]", llm.mask(account))
                self.assertNotIn("901234", llm.mask(account))

    def test_클라이언트는_시간이_달라도_하나만_만든다(self):
        llm._client.cache_clear()
        with patch.object(config, "OPENAI_API_KEY", "k"), patch("openai.OpenAI") as make:
            self.assertIs(llm._client(), llm._client())
            self.assertEqual(make.call_count, 1)
        llm._client.cache_clear()

    def test_실패는_한_번만_다시_하고_내용은_안_남긴다(self):
        with patch.object(config, "OPENAI_API_KEY", "k"), patch.object(config, "OPENAI_MODEL", "m"), \
                patch.object(llm, "_client") as client, self.assertLogs(llm.log, logging.WARNING) as logs:
            parse = client.return_value.with_options.return_value.responses.parse
            parse.side_effect = ValueError("비밀 답변")
            with self.assertRaises(llm.LlmError) as e:
                llm.ask("s", "u", forms.Extraction, "low", 10)
        self.assertEqual(parse.call_count, 2)
        self.assertNotIn("비밀", str(e.exception) + str(logs.output))


if __name__ == "__main__":
    unittest.main()
