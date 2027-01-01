"""채팅 SSE 시험. 검색과 LLM은 부르지 않는다. 실행: python -m unittest discover tests"""
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.rag.schemas import Found, RagInput, Report, Step
from app.routes import progress
from app.routes.chat import ChatError, ChatOut
from tests.test_thread_stream import parse_sse

ID = "0123456789abcdef" * 2
KEY = {"X-Internal-Key": "test-key"}
QUESTION = {"id": ID, "messages": [{"role": "user", "content": "월세 지원 돼?"}]}


def fake_find(_: RagInput, report: Report) -> Found:
    report(Step.SEARCH)
    return Found(hits=[], ask="무엇을 찾으세요?", understanding=None, input_tokens=0, output_tokens=0)


class ChatStreamTest(unittest.TestCase):
    def setUp(self) -> None:
        progress._kept.clear()
        self.client = TestClient(app)
        patcher = patch.object(config, "AI_INTERNAL_KEY", KEY["X-Internal-Key"])
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_단계_뒤에_답이_오고_끊겨도_다시_받음(self) -> None:
        with patch("app.routes.chat.find", fake_find):
            events = parse_sse(self.client.post("/api/chat", json=QUESTION).text)
        self.assertEqual([name for name, _ in events], ["step", "result"])
        self.assertEqual(ChatOut.model_validate(events[1][1]).reply, "무엇을 찾으세요?")
        self.assertEqual(self.client.get(f"/api/chat/answers/{ID}").json(), {"event": "result", "data": events[1][1]})

    def test_실패도_소식으로_남김(self) -> None:
        with patch("app.routes.chat.find", side_effect=ChatError(503, "AI_FAILED", "준비하지 못했어요")):
            events = parse_sse(self.client.post("/api/chat", json=QUESTION).text)
        self.assertEqual(events, [("error", {"code": "AI_FAILED", "message": "준비하지 못했어요"})])

    def test_회원의_답은_로그인하지_않은_길로_못_찾음(self) -> None:
        member = {**QUESTION, "id": f"7:{ID}"}
        with patch("app.routes.chat.find", fake_find):
            self.client.post("/internal/ai/chat/search", json=member, headers=KEY)
        self.assertEqual(self.client.get(f"/internal/ai/chat/answers/7:{ID}", headers=KEY).json()["event"], "step")   # 찾은 공고는 답이 아니라 남기지 않는다
        self.assertEqual(self.client.get(f"/api/chat/answers/7:{ID}").status_code, 422)
        self.assertEqual(self.client.get(f"/api/chat/answers/{ID}").status_code, 404)
        self.assertEqual(self.client.get(f"/internal/ai/chat/answers/7:{ID}").status_code, 401)
