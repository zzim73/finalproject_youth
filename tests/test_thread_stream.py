"""문서 작성 스레드 SSE 시험. LLM은 부르지 않는다. 실행: python -m unittest discover tests"""
import json
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.threads import drafts, llm
from tests.test_thread_drafts import NOTICE, checked, compared, confirm_for, field, revised, text
from tests.test_thread_forms import FORM, RESULT

KEY = {"X-Internal-Key": "test-key"}
USAGE = llm.Usage(model="m", inputTokens=10, outputTokens=5, latencyMs=3)


def parse_sse(raw: str) -> list[tuple[str, dict]]:
    events = []
    for block in raw.strip().split("\n\n"):
        if not block.strip():
            continue
        name, data = None, None
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
        if name is not None:
            events.append((name, data))
    return events


def fake_stream(model, chunk_size: int = 5):
    """Pydantic 모델을 JSON 조각으로 쪼개 ask_stream처럼 yield하고 마지막에 (model, USAGE)를 돌려준다"""
    raw = model.model_dump_json()

    def gen():
        for i in range(0, len(raw), chunk_size):
            yield raw[i:i + chunk_size]
        return model, USAGE

    return gen()


class SectionStreamParserTest(unittest.TestCase):
    def test_초안_JSON에서_핵심은_빼고_칸과_글만_1글자씩_추출한다(self):
        sample = json.dumps({
            "초안": [
                {"칸": "f1", "핵심": "노출되면 안 되는 핵심", "글": '첫 줄\n"인용" {월세} \\끝\\ \uac00'},
                {"칸": "f99", "핵심": "없는 칸", "글": "무시되어야 함"},
                {"칸": "f2", "핵심": "둘째 핵심", "글": "둘째 칸: [확인] {값}"},
            ]
        }, ensure_ascii=False)
        parser = drafts._SectionStream({"f1", "f2"})
        got: dict[str, list[str]] = {"f1": [], "f2": []}
        for ch in sample:  # 1글자씩 쪼개 이스케이프 경계까지 검증
            for fid, piece in parser.feed(ch):
                got[fid].append(piece)
        self.assertEqual("".join(got["f1"]), '첫 줄\n"인용" {월세} \\끝\\ 가')
        self.assertEqual("".join(got["f2"]), "둘째 칸: [확인] {값}")

    def test_유니코드_이스케이프가_조각나도_정확히_복원한다(self):
        raw = r'{"초안":[{"칸":"f1","핵심":"x","글":"\uac00\ub098"}]}'
        parser = drafts._SectionStream({"f1"})
        out = "".join(p for ch in raw for _, p in parser.feed(ch))
        self.assertEqual(out, "가나")

    def test_채팅_수정_JSON에서_요청의_뜻과_말은_빼고_고친_칸만_추출한다(self):
        raw = json.dumps({
            "요청의_뜻": "f1 줄이기",
            "고친_칸": [{"칸": "f1", "글": "줄인 글입니다."}],
            "말": "짧게 고쳤어요.",
        }, ensure_ascii=False)
        parser = drafts._SectionStream({"f1", "f2"})
        pairs = [pair for i in range(0, len(raw), 4) for pair in parser.feed(raw[i:i + 4])]
        self.assertTrue(all(fid == "f1" for fid, _ in pairs))
        self.assertEqual("".join(p for _, p in pairs), "줄인 글입니다.")


class AskStreamTest(unittest.TestCase):
    def _ctx(self, deltas, parsed, fail_after=None, error=ValueError("중간 끊김")):
        class Ctx:
            def __enter__(self_inner):
                return self_inner

            def __exit__(self_inner, *a):
                return False

            def __iter__(self_inner):
                for idx, d in enumerate(deltas):
                    if fail_after is not None and idx == fail_after:
                        raise error
                    yield SimpleNamespace(type="response.output_text.delta", delta=d)

            def get_final_response(self_inner):
                return SimpleNamespace(
                    output_parsed=parsed,
                    status="completed",
                    usage=SimpleNamespace(input_tokens=12, output_tokens=7),
                )

        return Ctx()

    def test_스트림_조각을_내보내고_최종_객체와_사용량을_돌려준다(self):
        parsed = text(f1="안녕")
        with patch.object(config, "OPENAI_API_KEY", "k"), patch.object(config, "OPENAI_MODEL", "m"), \
                patch.object(llm, "_client") as client:
            stream_fn = client.return_value.with_options.return_value.responses.stream
            stream_fn.return_value = self._ctx(['{"초안":', '[]}'], parsed)
            gen = llm.ask_stream("s", "010-1234-5678", drafts.Draft, "low", 10)
            chunks = []
            try:
                while True:
                    chunks.append(next(gen))
            except StopIteration as done:
                got, usage = done.value
        self.assertEqual(chunks, ['{"초안":', '[]}'])
        self.assertEqual(got, parsed)
        self.assertEqual((usage.inputTokens, usage.outputTokens), (12, 7))
        self.assertNotIn("5678", str(stream_fn.call_args))

    def test_조각을_보내기_전_실패는_재시도하고_보낸_뒤_실패는_재시도하지_않는다(self):
        parsed = text(f1="ok")
        with patch.object(config, "OPENAI_API_KEY", "k"), patch.object(config, "OPENAI_MODEL", "m"), \
                patch.object(llm, "_client") as client:
            stream_fn = client.return_value.with_options.return_value.responses.stream
            # 1) 보내기 전 실패 → 1회 재시도 후 성공
            stream_fn.side_effect = [ValueError("첫 실패"), self._ctx(["a"], parsed)]
            gen = llm.ask_stream("s", "u", drafts.Draft, "low", 10)
            chunks = []
            try:
                while True:
                    chunks.append(next(gen))
            except StopIteration as done:
                self.assertEqual(done.value[0], parsed)
            self.assertEqual(stream_fn.call_count, 2)

            # 2) 이미 조각을 보낸 뒤 실패 → 중복 방지를 위해 재시도 없이 즉시 LlmError
            stream_fn.reset_mock()
            stream_fn.side_effect = [self._ctx(["a", "b"], parsed, fail_after=1)]
            gen = llm.ask_stream("s", "u", drafts.Draft, "low", 10)
            self.assertEqual(next(gen), "a")
            with self.assertRaises(llm.LlmError):
                next(gen)
            self.assertEqual(stream_fn.call_count, 1)


    def test_다시_쓰다가_연결이_끊기면_앞의_초안을_돌려준다(self):
        req = drafts.DraftRequest(notice=NOTICE, fields=[field("f1")], answers=[dict(fieldId="f1", question="이유는?", answer="월세")], asked=True)
        first = text(f1="앞의 초안")
        raw = first.model_dump_json()
        for error in (httpx.RemoteProtocolError("끊김"), httpx.ReadTimeout("늦음")):
            with self.subTest(type(error).__name__), patch.object(config, "OPENAI_API_KEY", "k"), patch.object(config, "OPENAI_MODEL", "m"), \
                    patch.object(llm, "_client") as client, patch.object(llm, "ask", return_value=(checked(f1=["문제"]), USAGE)):
                client.return_value.with_options.return_value.responses.stream.side_effect = [
                    self._ctx([raw], first), self._ctx([raw[:5], raw[5:]], first, fail_after=1, error=error)]
                gen = drafts.make_drafts_stream(req)
                try:
                    while True:
                        next(gen)
                except StopIteration as done:
                    self.assertEqual(done.value.sections[0].text, "앞의 초안")

    def test_조각이_계속_와도_전체_시간이_지나면_멈춘다(self):
        with patch.object(config, "OPENAI_API_KEY", "k"), patch.object(config, "OPENAI_MODEL", "m"), \
                patch.object(llm, "_client") as client, patch.object(llm.time, "monotonic", side_effect=range(0, 1000, 4)):
            stream_fn = client.return_value.with_options.return_value.responses.stream
            stream_fn.return_value = self._ctx(["a"] * 50, text(f1="ok"))
            got = []
            with self.assertRaises(llm.LlmError):
                for chunk in llm.ask_stream("s", "u", drafts.Draft, "low", 20):
                    got.append(chunk)
        self.assertTrue(0 < len(got) < 50)
        self.assertEqual(stream_fn.call_count, 1)


class ThreadSseRouteTest(unittest.TestCase):
    def setUp(self):
        p = patch.object(config, "AI_INTERNAL_KEY", "test-key")
        p.start()
        self.addCleanup(p.stop)
        self.web = TestClient(app)

    def test_양식_읽기_SSE는_단계와_결과를_순서대로_보낸다(self):
        with patch.object(llm, "ask", return_value=(RESULT, USAGE)):
            r = self.web.post(
                "/internal/ai/forms/parse/stream",
                files=[("files", ("신청서.hwpx", FORM)), ("files", ("깨짐.hwp", b"xx"))],
                headers=KEY,
            )
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/event-stream", r.headers["content-type"])
        events = parse_sse(r.text)
        stages = [d["stage"] for name, d in events if name == "step"]
        self.assertEqual(stages, ["extract", "extract", "analyze", "verify"])
        self.assertEqual(events[-1][0], "result")
        self.assertEqual(len(events[-1][1]["fields"]), 4)
        self.assertEqual(events[-1][1]["skipped"][0]["file"], "깨짐.hwp")

    def test_양식_읽기_SSE_오류는_error_이벤트로_보낸다(self):
        r = self.web.post("/internal/ai/forms/parse/stream", files=[("files", ("깨짐.hwp", b"xx"))], headers=KEY)
        events = parse_sse(r.text)
        self.assertEqual(events[-1][0], "error")
        self.assertEqual(events[-1][1]["code"], "UNSUPPORTED_FILE")

        with patch.object(llm, "ask", side_effect=llm.LlmError("x")):
            r = self.web.post("/internal/ai/forms/parse/stream", files=[("files", ("신청서.hwpx", FORM))], headers=KEY)
        events = parse_sse(r.text)
        self.assertEqual(events[-1][0], "error")
        self.assertEqual(events[-1][1]["code"], "AI_FAILED")

    def test_비밀값이_틀리면_SSE도_401로_막는다(self):
        r1 = self.web.post("/internal/ai/forms/parse/stream", files=[("files", ("a.hwpx", FORM))])
        r2 = self.web.post("/internal/ai/drafts/stream", json=dict(notice=NOTICE, fields=[field("f1")], answers=[]))
        self.assertEqual((r1.status_code, r2.status_code), (401, 401))

    def test_초안_SSE_확인질문만_오면_글자_없이_결과로_끝난다(self):
        body = dict(notice=NOTICE, fields=[field("f1")], answers=[dict(fieldId="f1", question="이유는?", answer="월세")], asked=False)
        with patch.object(llm, "ask", return_value=(confirm_for("f1"), USAGE)):
            r = self.web.post("/internal/ai/drafts/stream", json=body, headers=KEY)
        events = parse_sse(r.text)
        self.assertEqual([n for n, _ in events], ["step", "result"])
        self.assertEqual(events[0][1]["stage"], "confirm")
        self.assertEqual(len(events[-1][1]["questions"]), 1)

    def test_초안_SSE는_검토_뒤_재작성까지_pass별로_글자를_흘려보낸다(self):
        body = dict(notice=NOTICE, fields=[field("f1")], answers=[dict(fieldId="f1", question="이유는?", answer="월세")], asked=True)
        streams = [fake_stream(text(f1="첫 초안")), fake_stream(text(f1="고친 초안"))]
        reviews = [(checked(f1=["문제"]), USAGE), (checked(f1=[]), USAGE)]
        with patch.object(llm, "ask_stream", side_effect=streams), patch.object(llm, "ask", side_effect=reviews):
            r = self.web.post("/internal/ai/drafts/stream", json=body, headers=KEY)
        events = parse_sse(r.text)
        stages = [d["stage"] for n, d in events if n == "step"]
        self.assertEqual(stages, ["write", "review", "write", "review"])
        p1 = "".join(d["text"] for n, d in events if n == "draft.delta" and d["pass"] == 1)
        p2 = "".join(d["text"] for n, d in events if n == "draft.delta" and d["pass"] == 2)
        self.assertEqual((p1, p2), ("첫 초안", "고친 초안"))
        self.assertEqual(events[-1][0], "result")
        self.assertEqual(events[-1][1]["sections"][0]["text"], "고친 초안")

    def test_초안_SSE는_다시_쓰는_칸의_글자만_보낸다(self):
        body = dict(notice=NOTICE, fields=[field("f1"), field("f2")], answers=[dict(fieldId=i, question="이유는?", answer="월세") for i in ("f1", "f2")], asked=True)
        streams = [fake_stream(text(f1="사유", f2="계획")), fake_stream(text(f1="바뀐 사유", f2="고친 계획"))]
        with patch.object(llm, "ask_stream", side_effect=streams), \
                patch.object(llm, "ask", side_effect=[(checked(f1=[], f2=["문제"]), USAGE), (checked(f2=[]), USAGE)]):
            events = parse_sse(self.web.post("/internal/ai/drafts/stream", json=body, headers=KEY).text)
        again = [d for n, d in events if n == "draft.delta" and d["pass"] == 2]
        self.assertEqual(({d["fieldId"] for d in again}, "".join(d["text"] for d in again)), ({"f2"}, "고친 계획"))
        self.assertEqual([s["text"] for s in events[-1][1]["sections"]], ["사유", "고친 계획"])

    def test_초안_SSE는_LangGraph를_지나고_일반_응답과_결과가_같다(self):
        body = dict(notice=NOTICE, fields=[field("f1")], answers=[dict(fieldId="f1", question="이유는?", answer="월세")], asked=True)
        first, second = text(f1="첫 초안"), text(f1="고친 초안")
        bad, good = (checked(f1=["문제"]), USAGE), (checked(f1=[]), USAGE)
        with patch.object(llm, "ask", side_effect=[(first, USAGE), bad, (second, USAGE), good]):
            plain = self.web.post("/internal/ai/drafts", json=body, headers=KEY).json()
        with patch.object(llm, "ask_stream", side_effect=[fake_stream(first), fake_stream(second)]), \
                patch.object(llm, "ask", side_effect=[bad, good]), \
                patch.object(drafts.graph, "stream", wraps=drafts.graph.stream) as ran:
            r = self.web.post("/internal/ai/drafts/stream", json=body, headers=KEY)
        self.assertEqual(ran.call_count, 1)
        self.assertEqual(parse_sse(r.text)[-1], ("result", plain))

    def _chat(self, streams, asks):
        body = dict(notice=NOTICE, fields=[field("f1")], answers=[dict(fieldId="f1", question="이유는?", answer="월세")], asked=True,
                    instruction="짧게", sections=[dict(fieldId="f1", text="원래 글")])
        with patch.object(llm, "ask_stream", side_effect=streams), patch.object(llm, "ask", side_effect=asks), \
                patch.object(drafts.revise_graph, "stream", wraps=drafts.revise_graph.stream) as ran:
            events = parse_sse(self.web.post("/internal/ai/drafts/stream", json=body, headers=KEY).text)
        self.assertEqual(ran.call_count, 1)
        return body, events

    def test_채팅_SSE도_LangGraph를_지나고_일반_응답과_결과가_같다(self):
        first, second = revised(f1="1등 글"), revised(말="다시 고쳤어요", f1="고친 글")
        bad, good = (compared(f1=["1등"]), USAGE), (compared(f1=[]), USAGE)
        body, events = self._chat([fake_stream(first), fake_stream(second)], [bad, good])
        with patch.object(llm, "ask", side_effect=[(first, USAGE), bad, (second, USAGE), good]):
            plain = self.web.post("/internal/ai/drafts", json=body, headers=KEY).json()
        self.assertEqual(events[-1], ("result", plain))
        self.assertEqual((plain["sections"][0]["text"], plain["reply"]), ("고친 글", "다시 고쳤어요"))
        self.assertEqual([d["stage"] for n, d in events if n == "step"], ["revise", "review", "revise", "review"])
        self.assertEqual("".join(d["text"] for n, d in events if n == "draft.delta" and d["pass"] == 2), "고친 글")

    def test_채팅에서_다시_고친_글을_확인하지_못하면_앞의_글을_준다(self):
        _, events = self._chat([fake_stream(revised(f1="앞의 글")), fake_stream(revised(말="새 말", f1="확인 못 한 글"))],
                               [(compared(f1=["문제"]), USAGE), llm.LlmError("x")])
        self.assertEqual(events[-1][0], "result")
        self.assertEqual((events[-1][1]["sections"][0]["text"], events[-1][1]["reply"]), ("앞의 글", "고쳤어요"))

    def test_글자는_초안을_다_쓰기_전에_나온다(self):
        req = drafts.DraftRequest(notice=NOTICE, fields=[field("f1")], answers=[dict(fieldId="f1", question="이유는?", answer="월세")], asked=True)
        draft, received, waited = text(f1="먼저 보이는 글"), threading.Event(), []

        def slow(*_):
            raw = draft.model_dump_json()
            yield raw[:-4]
            waited.append(received.wait(5))  # 앞의 글자를 받은 뒤에야 나머지를 쓴다
            yield raw[-4:]
            return draft, USAGE

        with patch.object(llm, "ask_stream", side_effect=slow), patch.object(llm, "ask", return_value=(checked(f1=[]), USAGE)):
            for name, _ in drafts.make_drafts_stream(req):
                if name == "draft.delta":
                    received.set()
        self.assertEqual(waited, [True])

    def test_재작성_스트림이_실패하면_앞의_초안을_안전하게_돌려준다(self):
        body = dict(notice=NOTICE, fields=[field("f1")], answers=[dict(fieldId="f1", question="이유는?", answer="월세")], asked=True)
        with patch.object(llm, "ask_stream", side_effect=[fake_stream(text(f1="앞의 초안")), llm.LlmError("x")]), \
                patch.object(llm, "ask", return_value=(checked(f1=["문제"]), USAGE)):
            r = self.web.post("/internal/ai/drafts/stream", json=body, headers=KEY)
        events = parse_sse(r.text)
        self.assertEqual(events[-1][0], "result")
        self.assertEqual(events[-1][1]["sections"][0]["text"], "앞의 초안")

    def test_채팅_피드백_SSE는_고친_칸만_스트리밍하고_되물으면_글자_없이_끝난다(self):
        base = dict(
            notice=NOTICE,
            fields=[field("f1", maxLength=50), field("f2", label="계획")],
            answers=[dict(fieldId="f1", question="이유는?", answer="월세")],
            slots=["월세"],
            asked=True,
            instruction="신청 사유를 짧게",
            sections=[dict(fieldId="f1", text="{월세}가 큽니다"), dict(fieldId="f2", text="그대로")],
        )
        with patch.object(llm, "ask_stream", return_value=fake_stream(drafts.Revision(요청의_뜻="f1을 짧게 줄임", 고친_칸=[drafts.고침(칸="f1", 글="{월세} 부담이 큽니다")], 말="고쳤어요"))), \
                patch.object(llm, "ask", return_value=(compared(f1=[]), USAGE)):
            r = self.web.post("/internal/ai/drafts/stream", json=base, headers=KEY)
        events = parse_sse(r.text)
        step_msgs = [d["message"] for n, d in events if n == "step"]
        self.assertIn("'신청 사유' 칸을 짧게 줄임", step_msgs)
        deltas = [d for n, d in events if n == "draft.delta"]
        self.assertTrue(deltas and all(d["fieldId"] == "f1" for d in deltas))
        self.assertEqual("".join(d["text"] for d in deltas), "{월세} 부담이 큽니다")
        self.assertEqual(events[-1][0], "result")
        self.assertEqual(events[-1][1]["reply"], "고쳤어요")

        # 어느 칸인지 모호해서 되묻는 경우
        with patch.object(llm, "ask_stream", return_value=fake_stream(revised(말="어느 칸을 고칠까요?"))):
            r = self.web.post("/internal/ai/drafts/stream", json=base, headers=KEY)
        events = parse_sse(r.text)
        self.assertEqual([n for n, _ in events], ["step", "result"])
        self.assertEqual(events[-1][1]["sections"], [])
        self.assertEqual(events[-1][1]["reply"], "어느 칸을 고칠까요?")


if __name__ == "__main__":
    unittest.main()
