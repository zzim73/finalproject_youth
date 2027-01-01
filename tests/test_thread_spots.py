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


def p(*texts, look=1):
    return "<p>" + "".join(f'<run charPrIDRef="{look}"><t>{t}</t></run>' for t in texts) + "</p>"


def table(*rows):
    """rows: [[칸 글, ...]]. 칸 글이 목록이면 여러 문단"""
    out = ""
    for r, row in enumerate(rows):
        out += "<tr>" + "".join(
            f'<tc><subList>{"".join(map(p, c if isinstance(c, list) else [c]))}</subList><cellAddr colAddr="{i}" rowAddr="{r}"/><cellSpan colSpan="1" rowSpan="1"/></tc>'
            for i, c in enumerate(row)) + "</tr>"
    return f"<p><run><tbl>{out}</tbl></run></p>"


def sized(*rows):
    """제목 줄과 본문 칸이 있는 표. rows: [[(글, 너비 mm, 높이 mm, 열 수), ...]]"""
    out = ""
    for r, row in enumerate(rows):
        col, tcs = 0, ""
        for t, w, h, span in row:
            tcs += (f'<tc><subList>{p(t, look=2)}</subList><cellAddr colAddr="{col}" rowAddr="{r}"/><cellSpan colSpan="{span}" rowSpan="1"/>'
                    f'<cellSz width="{w * 7200 // 25 + 99}" height="{h * 7200 // 25 + 99}"/></tc>')
            col += span
        out += f"<tr>{tcs}</tr>"
    return f"<p><run><tbl>{out}</tbl></run></p>"


def hwpx(*body):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Contents/header.xml", '<head><charPr id="1" textColor="#0000FF"><italic/></charPr>'
                   '<charPr id="2" textColor="#000000"/><charPr id="3" textColor="#1A1A1A"/><charPr id="4" textColor="#808080"/></head>')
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

    def test_성명_칸_옆에_도장_칸이_있으면_도장_칸에_쓴다(self):
        self.links = {1: "f1"}
        found = self.find([NAME], hwpx(p("신청서"), table(["성  명 : ", "      (인)"])))
        self.assertEqual([(s["paragraph"], s["start"], s["end"]) for s in found], [(3, 0, 6)])
        # 도장 칸에 이름을 적을 빈자리가 없으면 제목 칸에 쓴다. 다른 사람의 줄은 비운다
        found = self.find([NAME], hwpx(p("신청서"), table(["성명 :    ", "(인)"])))
        self.assertEqual([s["paragraph"] for s in found], [2])
        self.assertEqual(self.find([NAME], hwpx(p("신청서"), table(["대리인 성명 : ", "      (인)"]))), [])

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

    def test_표시하는_칸에는_글을_쓰지_않는다(self):
        self.links = {1: "f3"}
        for head, found in (("응답(예)", 0), ("동의 여부", 0), ("내용", 1)):
            with self.subTest(head=head):
                self.assertEqual(len(self.find([field("f3", "중복 신청 내역", "AI")], hwpx(table(["확인항목", head], ["중복 신청 내역", ""])))), found)

    def test_같은_줄의_다른_제목이_이름이면_비운다(self):
        form = hwpx(table(["지원 아이템 매출 비중", "아이템", "", "비중", ""]))
        for no, label, found in ((1, "지원 아이템 매출 비중", 0), (1, "지원 아이템", 1), (2, "지원 아이템 매출 비중", 1)):
            with self.subTest(no=no, label=label):
                self.links = {no: "f2"}
                self.assertEqual(len(self.find([field("f2", label)], form)), found)

    def test_제목에_뒷말이_더_있으면_AI_글을_쓰지_않는다(self):
        self.links = {1: "f3"}
        for title, found in ((["기업소개", "페이지"], 0), ("기업소개", 1), ("기업소개(500자)", 1), ("기업소개 및 연혁", 1), ("1. 기업소개", 1)):
            with self.subTest(title=title):
                self.assertEqual(len(self.find([field("f3", "기업소개", "AI")], hwpx(table([title, ""])))), found)

    def test_실무자와_담당자의_줄은_비운다(self):
        phone = field("f5", "휴대폰", common="전화번호")
        self.links = {1: "f5"}
        for row, found in ((["담당자", "휴대폰", ""], 0), (["실무자 성명", "김가상", "휴대폰", ""], 0), (["대표자(담당자)", "휴대폰", ""], 1)):
            with self.subTest(row=row):
                self.assertEqual(len(self.find([phone], hwpx(table(row)))), found)

    def test_번호가_붙은_둘째_사람의_줄은_비운다(self):
        form = hwpx(table(["대표제안자 ①", "성명", ""], ["대표제안자 ②", "성명", ""]))
        self.links = {1: "f1", 2: "f1"}
        self.assertEqual(len(self.find([NAME], form)), 1)

    def test_제목_옆을_꾸미는_칸에는_쓰지_않는다(self):
        self.links = {1: "f3"}
        self.assertEqual(self.find([WHY], hwpx(sized([("지원동기", 140, 10, 1), ("", 8, 10, 1)]))), [])  # 너무 좁은 칸
        body = [("아래에 적는다", 160, 60, 2)]
        self.assertEqual(self.find([WHY], hwpx(sized([("지원동기", 40, 8, 1), ("", 120, 8, 1)], body))), [])
        # 넓은 칸과 아래의 짧은 서약 문장은 그대로 둔다. 내 정보 칸은 좁아도 쓴다
        self.assertEqual(len(self.find([WHY], hwpx(sized([("지원동기", 40, 60, 1), ("", 120, 60, 1)], body)))), 1)
        self.assertEqual(len(self.find([WHY], hwpx(sized([("지원동기", 40, 9, 1), ("", 120, 9, 1)], [("위와 같이 신청합니다", 160, 10, 2)])))), 1)
        self.links = {1: "f2"}
        self.assertEqual(len(self.find([MONEY], hwpx(sized([("월세", 40, 8, 1), ("", 10, 8, 1)])))), 1)

    def test_제목_아래의_본문_칸에_든_안내를_바꾼다(self):
        form = hwpx(sized([("지원동기", 80, 5, 1), ("", 80, 5, 1)], [("", 80, 5, 1), ("", 80, 5, 1)], [(TELL, 160, 40, 2)]))
        self.links = {1: "f3"}
        self.guides = [spots.자리(번호=1, 이_자리는="", 칸들=["f3"], 줄들=[spots.줄(번호=1, 종류="안내")])]
        got = self.find([WHY], form)
        self.assertEqual([(s["paragraph"], "was" in s) for s in got], [(5, True)])

    def test_이름이_비슷하면_더_길게_맞는_줄에만_쓴다(self):
        fields = [field("f2", "전통문화 분야 세부 전공"), field("f4", "전통 외 분야 세부 전공")]
        form = hwpx(table(["연령대", "", ""], ["전통문화 분야", "세부 전공", ""], ["전통 외 분야", "세부 전공", ""]))
        for links, found in (({3: "f4"}, []), ({3: "f2", 4: "f4"}, ["f2", "f4"])):
            self.links = links
            self.assertEqual([s["fieldId"] for s in self.find(fields, form)], found)

    def test_한_칸에_안내가_둘이면_함께_쓰거나_남긴다(self):
        more = field("f4", "기술 보호 계획", "AI", guide="기술 유출을 막기 위한 보호 계획을 기재")
        form = hwpx(p("신청서"), table(["지원동기", [TELL, "기술 유출을 막기 위한 보호 계획을 기재"]]))
        for ids, found in ((("f3",), []), (("f3", "f4"), ["f3", "f4"])):
            self.guide("안내", "안내", ids=ids)
            self.assertEqual([s["fieldId"] for s in self.find([WHY, more], form)], found)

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

    def test_번호가_여러_단계인_제목도_알아본다(self):
        self.guide("안내")
        for title, found in (("1-1. 지원동기", 1), ("2.3) 지원동기", 1), ("1-1. 지원동기 ※ 없으면 생략", 1), ("1-1. 지원동기 평가표", 0), ("우리 지원동기", 0)):
            with self.subTest(title=title):
                self.assertEqual(len(self.find([WHY], hwpx(p("신청서"), table([title, TELL])))), found)

    def test_모두_색글씨면_적으라는_말이_없어도_묻는다(self):
        self.guide("안내", "안내")
        why = field("f3", "지원동기", "AI", guide="창업 배경, 목표 고객 등")
        form = hwpx(p("신청서"), table(["지원동기", ["창업 배경, 목표 고객 등", "주요 일정"]]))
        self.assertEqual(len(self.find([why], form)), 1)
        for look, found in ((2, 0), (3, 0), (4, 1)):  # 검은색, 검은색에 가까운 색, 회색. 한 줄이라도 보통 글이면 묻지 않는다
            with self.subTest(look=look):
                self.sent.clear()
                self.find([why], hwpx(p("신청서"), table(["지원동기", ["창업 배경, 목표 고객 등", "주요 일정"]]).replace(p("주요 일정"), p("주요 일정", look=look))))
                self.assertEqual(len(self.sent), found)

    def test_예시만_있으면_칸_이름이_똑같을_때만_지운다(self):
        self.guide("예시")
        result = field("f3", "기대성과", "AI")
        for title, look, found in (("기대성과", 1, 1), ("1. 기대성과", 1, 0), ("기대성과", 2, 0)):
            with self.subTest(title=title, look=look):
                form = table([title, "시제품 1건"]).replace(p("시제품 1건"), p("시제품 1건", look=look))
                self.assertEqual(len(self.find([result], hwpx(p("신청서"), form))), found)
        self.guide("남김")
        self.assertEqual(self.find([result], hwpx(p("신청서"), table(["기대성과", "시제품 1건"]))), [])

    def test_질문은_색글씨여도_지우지_않는다(self):
        why = field("f3", "지원동기", "AI", guide="왜 신청하게 되었나요?")
        self.find([why], hwpx(p("신청서"), table(["지원동기", "- 왜 신청하게 되었나요?"])))
        self.assertEqual(self.sent, [])

    def test_누름틀은_색글씨여도_묻지_않는다(self):
        form = table(["지원동기", "내용을 입력하세요."]).replace("<t>내용을", "<ctrl><fieldBegin/></ctrl><t>내용을")
        self.find([field("f3", "지원동기", "AI")], hwpx(p("신청서"), form))
        self.assertEqual(self.sent, [])

    def example(self, field_, *row, ids=None, kind="예시"):
        self.guide(kind, ids=ids or (field_["fieldId"],))
        self.sent.clear()
        return self.find([field_], hwpx(p("신청서"), table(list(row))))

    def test_내_정보_칸의_예시_값을_바꾼다(self):
        birth, opened = field("f1", "생년월일", common="생년월일"), field("f2", "사업개시일")
        for f, row, found in ((birth, ("생년월일", "2000.00.00"), 1), (opened, ("사업개시일", "2000.00.00"), 1),
                              (field("f2", "주소", common="주소"), ("주소", "(주민등록증 상 주소지 작성)"), 1),
                              (opened, ("설립일", "2000.00.00"), 0),          # 이름이 다름
                              (field("f2", "인원"), ("인원", "00명"), 0),      # 단위가 사라짐
                              (field("f2", "직책"), ("직책", "담당업무"), 0),  # 예시가 아니라 색글씨 제목
                              (NAME, ("성명", "(서명 또는 인)"), 0)):
            with self.subTest(row=row):
                self.assertEqual(len(self.example(f, *row)), found)
                self.assertEqual(bool(self.sent), bool(found))
        self.assertEqual(self.example(birth, "생년월일", "2000.00.00", kind="남김"), [])

    def test_예시_전화번호는_가려지지_않게_보낸다(self):
        phone = field("f1", "연락처", common="전화번호")
        self.assertEqual(len(self.example(phone, "연락처", "010-0000-0000")), 1)
        self.assertIn("1) 000-0000-0000", llm.mask(self.sent[-1]))
        self.example(phone, "연락처", "예시) 010-1234-5678")
        self.assertNotIn("1234", llm.mask(self.sent[-1]))

    def test_보통_글씨의_예시_값은_그대로_둔다(self):
        self.guide("예시", ids=("f2",))
        form = table(["기관명", "00대학교"]).replace(p("00대학교"), p("00대학교", look=2))
        self.assertEqual(self.find([field("f2", "기관명")], hwpx(p("신청서"), form)), [])

    def test_다른_사람의_예시_값에는_쓰지_않는다(self):
        phone = field("f1", "연락처", common="전화번호")
        for who, found in (("팀 장", 1), ("멘 토", 0), ("팀원", 0), ("확인자", 0), ("담당자", 0), ("보호자", 0)):
            with self.subTest(who=who):
                self.assertEqual(len(self.example(phone, who, "연락처", "010-0000-0000")), found)
        # 여러 줄을 묶는 제목이 신청자가 아니면 모르는 이름이어도 쓰지 않는다
        for who, found in (("팀 장", 1), ("자문 위원", 0)):
            with self.subTest(group=who):
                self.guide("예시", ids=("f1",))
                form = table([who, "연락처", "010-0000-0000"]).replace('rowSpan="1"', 'rowSpan="2"', 1)
                self.assertEqual(len(self.find([phone], hwpx(p("신청서"), form))), found)

    def test_예시_값_자리에는_한_칸만_쓴다(self):
        fields = [field("f1", "팀명"), field("f2", "팀명", section="소개")]
        form = hwpx(p("신청서"), table(["팀명", "000(예시)"]))
        for ids, found in ((("f2",), ["f2"]), (("f1", "f2"), []), ((), [])):
            self.guide("예시", ids=ids)
            self.assertEqual([s["fieldId"] for s in self.find(fields, form)], found)

    def test_두_값을_함께_적는_칸은_그대로_둔다(self):
        fields = [field("f1", "희망업종"), field("f2", "기업명")]
        self.guide("안내", ids=("f1",))
        self.assertEqual(self.find(fields, hwpx(p("신청서"), table(["희망업종", "※ 희망업종과 기업명 기재"]))), [])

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
