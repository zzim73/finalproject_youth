"""OpenAI 호출 한 곳. 실패하면 이유를 담아 LlmError를 낸다"""
import requests
from pydantic import BaseModel

from .. import config
from .schemas import LlmReply, Message

URL = "https://api.openai.com/v1/chat/completions"
TIMEOUT_SECONDS = 90


class LlmError(RuntimeError):
    pass


def chat(system: str, messages: list[Message], shape: type[BaseModel] | None = None) -> LlmReply:
    """shape를 주면 그 모양의 JSON으로만 답하게 한다"""
    if not config.OPENAI_API_KEY or not config.OPENAI_MODEL:
        raise LlmError(".env에 OPENAI_API_KEY와 OPENAI_MODEL이 필요해요.")
    try:
        r = requests.post(
            URL,
            headers={"Authorization": f"Bearer {config.OPENAI_API_KEY}"},
            json={
                "model": config.OPENAI_MODEL,
                # 비워 두면 OpenAI 프로젝트 설정에 따라 대화가 따로 저장될 수 있다. 화면의 동의서에 적은 보관 기간과 맞춘다
                "store": False,
                "messages": [{"role": "system", "content": system}] + [m.model_dump() for m in messages],
                **({"response_format": {"type": "json_schema", "json_schema": {"name": shape.__name__, "strict": True, "schema": shape.model_json_schema()}}} if shape else {}),
            },
            timeout=TIMEOUT_SECONDS,
        )
        if r.status_code == requests.codes.unauthorized:
            # OpenAI의 401 안내문에는 키 일부가 들어 있어 그대로 보여 주지 않는다
            raise LlmError("OpenAI 오류 401: API 키가 맞지 않아요.")
        body = r.json()
    except requests.RequestException as e:
        raise LlmError(f"OpenAI 호출 실패: {e}") from e
    if not r.ok:
        raise LlmError(f"OpenAI 오류 {r.status_code}: {body.get('error', {}).get('message', r.reason)}")
    text = body["choices"][0]["message"]["content"]
    if not text or not text.strip():
        raise LlmError(f"OpenAI가 빈 답을 보냈어요 (finish_reason={body['choices'][0].get('finish_reason')}).")
    return LlmReply(
        text=text.strip(),
        input_tokens=body["usage"]["prompt_tokens"],
        output_tokens=body["usage"]["completion_tokens"],
    )
