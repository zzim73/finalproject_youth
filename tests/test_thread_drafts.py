"""질문과 초안 시험. LLM은 부르지 않는다. 실행: python -m unittest discover tests"""
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.threads import drafts, llm

KEY = {"X-Internal-Key": "test-key"}
USAGE = llm.Usage(model="m", inputTokens=10, outputTokens=1, latencyMs=5)
NOTICE = dict(title="공고", purpose=None, applyStart=None, applyEnd=None, applyMethods=[], docsStart=None, docsEnd=None)


def field(id, **more):
    return dict(fieldId=id, form="신청서", section=None, label="신청 사유", kind="서술", fillBy="AI", maxLength=None,
                lengthGuide=None, guide=None, when="항상", condition=None, notes=[], common=None) | more


def ask_for(*ids):
    return drafts.Questions(질문들=[drafts.질문(칸=i, 칸이_묻는_것="", 질문=f"{i} 질문", 예시="예: 예시") for i in ids])


def confirm_for(*ids):
    return drafts.Confirms(질문들=[drafts.확인질문(칸=i, 빠진_것="", 질문=f"{i} 맞나요?") for i in ids])


def text(**by):
    return drafts.Draft(초안=[drafts.글(칸=i, 핵심="", 글=t) for i, t in by.items()])


def checked(more=(), **bad):
    return drafts.Review(검토=[drafts.확인(칸=i, 지어낸_내용=b, 빠진_답=[], 고칠_점=[], 더_알려_주면_좋은_것=list(more)) for i, b in bad.items()])


def revised(말="고쳤어요", **by):
    return drafts.Revision(요청의_뜻="", 고친_칸=[drafts.고침(칸=i, 글=t) for i, t in by.items()], 말=말)


def compared(**bad):
    return drafts.RevisionCheck(검토=[drafts.고침확인(칸=i, 지어낸_내용=b, 안_지킨_요청=[]) for i, b in bad.items()])


class DraftsTest(unittest.TestCase):
    def setUp(self):
        p = patch.object(config, "AI_INTERNAL_KEY", "test-key")
        p.start()
        self.addCleanup(p.stop)
        self.web = TestClient(app)

    def send(self, path, replies, headers=KEY, **body):
        body = dict(notice=NOTICE, fields=[field("f1")]) | body
        with patch.object(llm, "ask", side_effect=[r if isinstance(r, Exception) else (r, USAGE) for r in replies]) as self.ask:
            return self.web.post("/internal/ai" + path, json=body, headers=headers)

    def draft(self, replies, answer="월세가 부담됩니다", **body):
        body.setdefault("answers", [dict(fieldId="f1", question="이유는?", answer=answer)])
        r = self.send("/drafts", replies, **body)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_비밀값이_틀리면_막는다(self):
        for path in ("/questions", "/drafts"):
            self.assertEqual(self.send(path, [], headers={}, answers=[]).status_code, 401)

    def revise(self, replies, **body):
        return self.draft(replies, **dict(instruction="신청 사유를 짧게", fields=[field("f1", maxLength=20), field("f2", label="계획")], slots=["월세"],
                                          sections=[dict(fieldId="f1", text="{월세}가 큽니다"), dict(fieldId="f2", text="그대로")]) | body)

    def test_채팅은_고친_칸만_돌려준다(self):
        out = self.revise([revised(f1="{월세}와 {직장}", f2="그대로", f9="없는 칸"), compared(f1=[])])
        self.assertEqual(out["sections"], [dict(fieldId="f1", text="{월세}와 [확인 필요: 직장]")])
        self.assertEqual((out["reply"], out["questions"]), ("고쳤어요", []))
        self.assertTrue(all(r["passed"] for r in out["review"]))

    def test_채팅에서_되물으면_검토하지_않는다(self):
        out = self.revise([revised(말="f2 칸인가요?")])
        self.assertEqual((out["sections"], out["reply"], self.ask.call_count), ([], "'계획' 칸인가요?", 1))

    def test_채팅에서_지어내면_한_번만_다시_고친다(self):
        out = self.revise([revised(f1="1등을 했다"), compared(f1=["1등"]), revised(f1="큽니다"), compared(f1=[])])
        self.assertEqual((out["sections"][0]["text"], self.ask.call_count), ("큽니다", 4))
        out = self.revise([revised(f1="7등"), compared(f1=[]), revised(f1="8등"), compared(f1=[])])
        self.assertEqual([r["details"] for r in out["review"] if not r["passed"]], [["답에 없는 숫자 8"]])
        out = self.revise([revised(f1="9등"), compared(f1=[]), llm.LlmError("x")])
        self.assertEqual(out["sections"][0]["text"], "9등")

    def test_채팅에서_말한_숫자는_지어낸_것이_아니다(self):
        out = self.revise([revised(f1="3년 했습니다"), compared(f1=[])], instruction="3년 했다고 써 줘")
        self.assertTrue(all(r["passed"] for r in out["review"]))
        self.assertEqual(self.revise([revised(f1="5년입니다"), compared(f1=[])], turns=[dict(who="신청자", text="5년이에요")])["review"][0]["details"], [])

    def test_질문은_칸마다_하나이고_없는_칸은_기본_질문(self):
        r = self.send("/questions", [ask_for("f1", "f1", "f1", "f1", "f9")],
                      fields=[field("f1"), field("f2"), field("f3", fillBy="USER")])
        self.assertEqual([q["fieldId"] for q in r.json()["questions"]], ["f1", "f2"])
        self.assertEqual(r.json()["questions"][0]["example"], "예시")

    def test_서술_칸이_없으면_LLM을_부르지_않는다(self):
        r = self.send("/questions", [], fields=[field("f1", fillBy="USER")])
        self.assertEqual(r.json()["questions"], [])
        self.assertEqual(self.draft([], fields=[field("f1", fillBy="USER")])["sections"], [])

    def test_초안_전에_칸마다_최대_1개만_더_묻는다(self):
        out = self.draft([confirm_for("f2", "f1", "f1", "f1", "f1", "f9")], fields=[field("f1"), field("f2")])
        self.assertEqual(([q["fieldId"] for q in out["questions"]], out["sections"]), (["f1", "f2"], []))

    def test_더_물을_것이_없으면_바로_초안을_쓴다(self):
        out = self.draft([confirm_for(), text(f1="글입니다."), checked(f1=[])])
        self.assertEqual((out["questions"], out["sections"][0]["text"], self.ask.call_count), ([], "글입니다.", 3))

    def test_확인_질문에_직접_적은_답도_글쓰기에_넘긴다(self):
        answers = [dict(fieldId="f1", question="무엇인가요?", answer="휴대폰 교육"),
                   dict(fieldId="f1", question="사진 보내기부터 알려 드리나요?", answer="아니요, 길 찾기부터 2명씩 해요", more=True)]
        out = self.draft([text(f1="2명씩 길 찾기를 알려 드립니다."), checked(f1=[])], asked=True, answers=answers)
        for call in self.ask.call_args_list:  # 글쓰기와 검토 모두 짐작보다 적은 답을 따른다
            self.assertIn("아니요, 길 찾기부터 2명씩 해요 (신청자가 직접 적음. 질문에 적힌 짐작과 다르면 이 답이 맞다)", call.args[1])
        self.assertTrue(all(c["passed"] for c in out["review"]))

    def test_이미_확인질문을_받은_칸은_다시_묻지_않는다(self):
        answers = [
            dict(fieldId="f1", question="무엇인가요?", answer="가계부 앱", more=False),
            dict(fieldId="f1", question="자동 기록인가요?", answer="네", more=True),
            dict(fieldId="f2", question="차별점은?", answer="간단해요", more=False),
        ]
        out = self.draft([confirm_for("f1", "f2")], fields=[field("f1"), field("f2")], answers=answers)
        self.assertEqual([q["fieldId"] for q in out["questions"]], ["f2"])
        self.assertNotIn("- f1:", self.ask.call_args.args[1])

    def test_확인받지_않은_짐작은_글쓰기에_넘기지_않는다(self):
        answers = [dict(fieldId="f1", question=q, answer=a, more=m) for q, a, m in [
            ("무엇인가요?", "가계부 앱", False), ("해외 계획이 있나요?", "아니요", False),
            ("5분 걸리나요?", "네", True), ("그래프도 있나요?", "아니요", True), ("알림도 있나요?", "", True),
        ]]
        out = self.draft([text(f1="가계부 앱입니다. 5분이면 됩니다."), checked(f1=[])], asked=True, answers=answers)
        for call in self.ask.call_args_list:
            self.assertIn("해외 계획이 있나요?", call.args[1])  # 1차 질문의 "아니요"는 유지한다
            self.assertIn("5분 걸리나요?", call.args[1])
            self.assertNotIn("그래프", call.args[1])
            self.assertNotIn("알림", call.args[1])
        self.assertTrue(all(c["passed"] for c in out["review"]))  # "네"라고 한 질문의 숫자는 지어낸 것이 아니다

    def test_답이_넉넉한데_짧으면_다시_쓴다(self):
        half = drafts.ENOUGH // 2
        answers = [dict(fieldId="f1", question="이유는?", answer="나" * half), dict(fieldId="f1", question="다" * half, answer="네", more=True)]
        long = "가" * drafts.LENGTH[0]
        out = self.draft([text(f1="짧음"), checked(f1=[]), text(f1=long), checked(f1=[])], asked=True, answers=answers)
        self.assertEqual(out["sections"][0]["text"], long)
        self.draft([text(f1="짧음"), checked(f1=[])], asked=True, answers=answers[:1])  # 재료가 적으면 억지로 늘리지 않는다
        self.draft([text(f1="짧음"), checked(f1=[])], asked=True, answers=answers, fields=[field("f1", maxLength=100)])

    def test_짧은_글에만_더_알려_줄_것을_붙인다(self):
        out = self.draft([text(f1="f1 글"), checked(f1=[], more=["가", "나", "다"])], asked=True)
        self.assertEqual((out["review"][-1]["criterion"], out["review"][-1]["details"]), (drafts.MORE, ["가", "나"]))
        out = self.draft([text(f1="가" * drafts.LENGTH[0]), checked(f1=[], more=["가"])], asked=True)
        self.assertEqual(len(out["review"]), 3)

    def test_문장_속_칸_번호는_칸_이름으로_바꾼다(self):
        q = drafts.질문(칸="f1", 칸이_묻는_것="", 질문="f2에서 소개한 것과 [f1]는 같나요? f99, f2 칸로", 예시="예: f2")
        out = self.send("/questions", [drafts.Questions(질문들=[q])], fields=[field("f1"), field("f2", label="소개")]).json()["questions"][0]
        self.assertEqual(out["question"], "'소개' 칸에서 소개한 것과 '신청 사유' 칸은 같나요? f99, '소개' 칸으로")
        self.assertEqual(out["example"], "'소개' 칸")
        out = self.draft([text(f1="f1 글"), checked(f1=["f1의 내용"]), text(f1="f1 글"), checked(f1=["f1의 내용"])], asked=True)
        self.assertEqual(out["sections"][0]["text"], "'신청 사유' 칸 글")
        self.assertEqual(out["review"][0]["details"], ["'신청 사유' 칸의 내용"])

    def test_이미_물었으면_다시_묻지_않는다(self):
        out = self.draft([text(f1="글입니다."), checked(f1=[])], asked=True)
        self.assertEqual(out["sections"], [{"fieldId": "f1", "text": "글입니다."}])
        self.assertTrue(all(c["passed"] for c in out["review"]))
        self.assertEqual(out["usage"]["inputTokens"], 20)

    def test_문제가_있으면_한_번만_다시_쓴다(self):
        out = self.draft([text(f1="가"), checked(f1=["가"]), text(f1="나"), checked(f1=["나"])], asked=True)
        self.assertEqual((self.ask.call_count, out["sections"][0]["text"]), (4, "나"))
        self.assertEqual([c["passed"] for c in out["review"]], [False, True, True])

    def test_문제_있는_칸만_다시_쓰고_나머지는_그대로_둔다(self):
        both = dict(asked=True, fields=[field("f1"), field("f2", label="계획")],
                    answers=[dict(fieldId=i, question="무엇?", answer=a) for i, a in (("f1", "월세"), ("f2", "저축"))])
        first = [text(f1="처음 사유", f2="처음 계획"), checked(f1=[], f2=["처음"], more=["가"])]
        # 쓰라고 하지 않은 칸을 AI가 적어 보내도 글과 검토 결과가 바뀌지 않는다
        out = self.draft(first + [text(f1="바뀐 사유", f2="고친 계획"), checked(f1=["엉뚱함"], f2=[], more=["나"])], **both)
        self.assertEqual([s["text"] for s in out["sections"]], ["처음 사유", "고친 계획"])
        self.assertTrue(all(c["passed"] for c in out["review"] if c["criterion"] != drafts.MORE))
        self.assertEqual({c["fieldId"]: c["details"] for c in out["review"] if c["criterion"] == drafts.MORE}, {"f1": ["가"], "f2": ["나"]})
        for call in self.ask.call_args_list[2:]:
            self.assertNotIn("- f1:", call.args[1])  # 쓸 칸에는 없고
            self.assertIn("다른 칸의 글:\n[f1] 신청 사유: 처음 사유", call.args[1])  # 참고로만 넘긴다
            self.assertIn("- f2:", call.args[1])
        out = self.draft(first + [text(), checked(f2=["처음"])], **both)  # 다시 쓸 칸을 빠뜨리면 앞의 글이 남는다
        self.assertEqual([s["text"] for s in out["sections"]], ["처음 사유", "처음 계획"])
        out = self.draft(first + [text(f2="고친 계획"), llm.LlmError("x")], **both)
        self.assertEqual([s["text"] for s in out["sections"]], ["처음 사유", "처음 계획"])

    def test_다시_쓰다가_실패하면_앞의_초안을_준다(self):
        first = [text(f1="가"), checked(f1=["가"])]
        for rest in ([llm.LlmError("x")], [text(f1="나"), llm.LlmError("x")]):
            out = self.draft(first + rest, asked=True)
            self.assertEqual((out["sections"][0]["text"], out["review"][0]["details"]), ("가", ["가"]))

    def test_시간이_모자라면_다시_쓰지_않는다(self):
        with patch.object(drafts, "TIMEOUT", drafts.REWRITE_NEEDS):
            self.draft([text(f1="가"), checked(f1=["가"])], asked=True)
        self.assertEqual(self.ask.call_count, 2)

    def test_없는_자리는_확인_필요로_바꾼다(self):
        out = self.draft([text(f1="월세 { 월세 }, {직장}"), checked(f1=[])], asked=True, slots=["월세"])
        self.assertEqual(out["sections"][0]["text"], "월세 {월세}, [확인 필요: 직장]")

    def test_코드로_숫자와_글자_수와_빈_칸을_본다(self):
        req = drafts.DraftRequest(notice=NOTICE, fields=[field("f1", maxLength=10), field("f2")],
                                  answers=[dict(fieldId="f1", question="99명?", answer="1,000명")])
        got = drafts.code_check({"req": req, "draft": {"f1": "1000명 중 99명 [확인 필요: 6개월]", "f2": ""}})
        self.assertEqual(got["f1"]["지어낸_내용"], ["답에 없는 숫자 99"])
        self.assertIn("10자를 넘음", got["f1"]["고칠_점"][0])
        self.assertEqual(got["f2"]["고칠_점"], ["칸이 비어 있음"])

    def test_선택_칸은_답이_없으면_건너뛴다(self):
        out = self.draft([], answer="없음", fields=[field("f1", when="선택")])
        self.assertEqual((out["skippedFields"], out["sections"]), (["f1"], []))

    def test_답변의_유선전화를_가린다(self):
        self.draft([text(f1="가"), checked(f1=[])], answer="02-123-4567, 062) 123-4567로 연락", asked=True)
        for call in self.ask.call_args_list:
            self.assertNotIn("4567", call.args[1])

    def test_LLM이_실패하면_502(self):
        for path in ("/questions", "/drafts"):
            r = self.send(path, [llm.LlmError("x")], answers=[])
            self.assertEqual((r.status_code, r.json()["detail"]["code"]), (502, "AI_FAILED"))

    def test_답_모양의_이름은_영어(self):
        for shape in (drafts.Questions, drafts.Confirms, drafts.Draft, drafts.Review):
            self.assertRegex(shape.__name__, r"^[a-zA-Z0-9_-]+$")


if __name__ == "__main__":
    unittest.main()
