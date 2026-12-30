"""자리 찾기 시험. LLM은 부르지 않는다. 실행: python -m unittest discover tests"""
import hashlib
import io
import json
import re
import unittest
import zipfile
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.threads import llm, spots

KEY = {"X-Internal-Key": "test-key"}
USAGE = llm.Usage(model="m", inputTokens=1, outputTokens=1, latencyMs=1)


def p(*texts):
    return "<p>" + "".join(f'<run charPrIDRef="1"><t>{t}</t></run>' for t in texts) + "</p>"


def table(*rows):
    """rows: [[칸 글, ...]]. 칸 글이 목록이면 여러 문단"""
    out = ""
    for r, row in enumerate(rows):
        out += "<tr>" + "".join(
            f'<tc><subList>{"".join(map(p, c if isinstance(c, list) else [c]))}</subList><cellAddr colAddr="{i}" rowAddr="{r}"/><cellSpan colSpan="1" rowSpan="1"/></tc>'
            for i, c in enumerate(row)) + "</tr>"
    return f"<p><run><tbl>{out}</tbl></run></p>"


def hwpx(*body):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Contents/header.xml", '<head><charPr id="1" textColor="#0000FF"><italic/></charPr></head>')
        z.writestr("Contents/section0.xml", f"<sec>{''.join(body)}</sec>")
    return buf.getvalue()


def field(id, label, fillBy="USER", **more):
    return dict(fieldId=id, form="신청서", section=None, label=label, fillBy=fillBy, kind="기본정보", when="항상") | more


NAME, MONEY = field("f1", "성명", common="성명"), field("f2", "월세")
WHY = field("f3", "지원동기", "AI", guide="신청 동기를 자유롭게 기술")
TELL = "신청 동기를 자유롭게 기술"


class SpotsTest(unittest.TestCase):
    def setUp(self):
        self.links, self.guides, self.sent = {}, [], []
        for x in (patch.object(config, "AI_INTERNAL_KEY", "test-key"), patch.object(llm, "ask", side_effect=self.answer)):
            x.start()
            self.addCleanup(x.stop)
        self.web = TestClient(app)

    def answer(self, system, user, shape, *_):
        self.sent.append(user)
        if shape is spots.Guides:
            return spots.Guides(자리들=self.guides), USAGE
        nos = re.search(r"답할 번호: (.*)$", user)[1].split(", ")
        return spots.Links(짝들=[spots.짝(번호=int(n), 빈자리가_묻는_것="", 칸=self.links.get(int(n), "없음")) for n in nos]), USAGE

    def send(self, fields, *files, headers=KEY):
        return self.web.post("/internal/ai/forms/spots", headers=headers, data={"fields": json.dumps(fields)},
                             files=[("files", (f"{n}.hwpx", f)) for n, f in enumerate(files, 1)])

    def find(self, fields, *files):
        r = self.send(fields, *files)
        self.assertEqual(r.status_code, 200)
        return [{k: v for k, v in s.items() if v is not None} for s in r.json()["spots"]]

    def guide(self, *kinds, ids=("f3",)):
        self.guides = [spots.자리(번호=1, 이_자리는="", 칸들=list(ids), 줄들=[spots.줄(번호=i, 종류=k) for i, k in enumerate(kinds, 1)])]

    def test_비밀값과_모양을_확인한다(self):
        self.assertEqual(self.send([NAME], hwpx(), headers={}).status_code, 401)
        self.assertEqual(self.send([{"fieldId": "f1"}], hwpx()).status_code, 400)

    def test_빈_칸과_줄_안의_빈자리를_찾는다(self):
        self.links = {1: "f2", 2: "f1"}
        found = self.find([NAME, MONEY], hwpx(p("신청서"), table(["월세", ""]), p("성명 :      (서명)")))
        self.assertEqual(found, [{"fieldId": "f2", "file": 1, "section": 0, "paragraph": 3},
                                 {"fieldId": "f1", "file": 1, "section": 0, "paragraph": 4, "start": 4, "end": 10}])

    def test_AI가_골라도_이름이나_사람이_다르면_비운다(self):
        self.links = {1: "f2", 2: "f1"}
        self.assertEqual(self.find([NAME, MONEY], hwpx(p("신청서"), table(["보증금", ""], ["대리인 성명", ""]))), [])

    def test_열_제목이_다른_칸이면_비운다(self):
        self.links = {1: "f2"}
        self.assertEqual(self.find([field("f2", "총액"), field("f4", "세부내용")], hwpx(p("신청서"), table(["활동명", "세부내용", "예산"], ["총액", "", "2,000"]))), [])

    def test_항목의_값을_합계_줄에_쓰지_않는다(self):
        form = table(["항목", "산출내역"], ["총 계", ""], ["보증금", ""])
        for picked in ({1: "f2"}, {1: "f2", 2: "f2"}):  # 둘 다 골라도 보증금 줄로 옮겨 가지 않는다
            self.links = picked
            self.assertEqual(self.find([field("f2", "산출내역", section="예산집행 계획")], hwpx(form)), [])
        self.links = {1: "f2"}
        self.assertEqual(len(self.find([field("f2", "총계 산출내역", section="예산")], hwpx(form))), 1)

    def test_다른_열의_제목이_든_이름이면_비운다(self):
        form = table(["항목", "예산액", "산출내역"], ["보증금", "", ""])
        for no, found in ((1, 0), (2, 1)):
            self.links = {no: "f2"}
            self.assertEqual(len(self.find([field("f2", "보증금 산출내역", section="보증금")], hwpx(form))), found)

    def test_안내_글은_둘이_같을_때만_지운다(self):
        form = hwpx(p("신청서"), table(["지원동기", [TELL, "예) 이웃과 지내고 싶어서"]]))
        self.guide("안내", "예시")
        self.assertEqual(self.find([WHY], form), [{"fieldId": "f3", "file": 1, "section": 0, "paragraph": 3,
                                                  "was": hashlib.sha256(f"{TELL}\n예) 이웃과 지내고 싶어서".encode()).hexdigest()}])
        self.assertIn("색 #0000FF, 기울임", self.sent[-1])
        for bad in (lambda: self.guide("안내", "남김"), lambda: self.guide("안내"), lambda: self.guide("안내", "예시", ids=())):
            bad()
            self.assertEqual(self.find([WHY], form), [])

    def test_안내가_아닌_글은_묻지도_않는다(self):
        self.guide("안내")
        self.assertEqual(self.find([WHY], hwpx(p("신청서"), table(["지원동기", "지원동기 작성의 충실성"]))), [])
        self.assertEqual(self.sent, [])

    def test_지울_글_안에_다른_빈자리가_있으면_그대로_둔다(self):
        self.guide("안내", "예시")
        self.links = {1: "f1"}
        found = self.find([NAME, WHY], hwpx(p("신청서"), table(["지원동기", [TELL, "성명 :    (서명)"]])))
        self.assertEqual([s["fieldId"] for s in found], ["f1"])

    def test_서식이_없는_파일은_묻지_않고_깨진_파일은_건너뛴다(self):
        self.links = {1: "f2"}
        found = self.find([MONEY, field("f9", "다른 칸", form="위임장")], b"broken", hwpx(p("공고문"), table(["월세", ""])), hwpx(p("신청서"), table(["월세", ""])))
        self.assertEqual([s["file"] for s in found], [3])

    def test_AI가_실패하면_반만_돌려주지_않는다(self):
        with patch.object(llm, "ask", side_effect=llm.LlmError("시간 초과")):
            r = self.send([MONEY], hwpx(p("신청서"), table(["월세", ""])))
        self.assertEqual((r.status_code, r.json()["detail"]["code"]), (502, "AI_FAILED"))


if __name__ == "__main__":
    unittest.main()
