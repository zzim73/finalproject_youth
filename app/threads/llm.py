"""스레드의 LLM 호출은 모두 여기를 지난다: 민감한 번호 가리기, 정해진 모양으로 받기, 사용량 세기"""
import logging
import re
import time
from collections.abc import Generator
from functools import cache

import httpx
import openai
from pydantic import BaseModel

from .. import config

log = logging.getLogger(__name__)

RRN = re.compile(r"(?<!\d)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\s*[-–]?\s*[1-8]\d{6}(?!\d)")
ACCOUNT = re.compile(
    r"((?:(?:계좌|통장)\s*(?:번호)?\s*[:：]?\s*)?(?:[가-힣]{1,6}(?:은행|뱅크))|(?:계좌|통장)\s*(?:번호)?\s*[:：]?)"
    r"([^\d]{0,10})(?!(?:19|20)\d{2}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])(?!-?\d))\d[\d-]{8,18}\d"  # 2026-12-26 같은 날짜는 뺀다
)
PHONE = re.compile(r"(?<!\d)01[016789][-.\s)]?\d{3,4}[-.\s]?\d{4}(?!\d)")
LANDLINE = re.compile(r"(?<!\d)0(?:2|[3-6]\d|70)[-.\s)]\s?\d{3,4}[-.\s]\d{4}(?!\d)")
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


class LlmError(Exception):
    """LLM이 답을 주지 못함. 내용에는 개인정보가 섞일 수 있어 종류만 담는다"""


class Usage(BaseModel):
    model: str
    inputTokens: int
    outputTokens: int
    latencyMs: int


def mask(text: str) -> str:
    text = RRN.sub("[주민등록번호 가림]", text)
    text = ACCOUNT.sub(r"\1\2[계좌번호 가림]", text)
    text = PHONE.sub("[연락처 가림]", text)
    return EMAIL.sub("[이메일 가림]", text)


def mask_landline(text: str) -> str:
    """사용자 답변에만 쓴다. 공고문에 적힌 기관 전화번호까지 가리면 원문 대조가 어긋난다"""
    return LANDLINE.sub("[연락처 가림]", text)


@cache
def _client() -> openai.OpenAI:
    return openai.OpenAI(api_key=config.OPENAI_API_KEY, max_retries=0)


def ask[T: BaseModel](system: str, user: str, shape: type[T], effort: str, timeout: float) -> tuple[T, Usage]:
    """실패하면 한 번만 다시 부른다. 시간 초과는 Spring도 이미 포기했을 때라 다시 부르지 않는다"""
    if not config.OPENAI_API_KEY or not config.OPENAI_MODEL:
        raise LlmError("설정 없음: OPENAI_API_KEY, OPENAI_MODEL")
    start = time.monotonic()
    for last in (False, True):
        left = timeout - (time.monotonic() - start)
        try:
            r = _client().with_options(timeout=max(left, 1)).responses.parse(
                model=config.OPENAI_MODEL,
                input=[{"role": "system", "content": system}, {"role": "user", "content": mask(user)}],
                text_format=shape,
                reasoning={"effort": effort},
                max_output_tokens=60_000,
                store=False,
            )
            if r.output_parsed is None:
                raise ValueError(r.status)
            return r.output_parsed, Usage(
                model=config.OPENAI_MODEL, inputTokens=r.usage.input_tokens, outputTokens=r.usage.output_tokens,
                latencyMs=round((time.monotonic() - start) * 1000))
        except (openai.OpenAIError, ValueError) as e:  # ValueError: 답의 모양이 틀림 (pydantic 오류 포함)
            name = type(e).__name__
            log.warning("LLM 실패: %s", name)
            if last or isinstance(e, (openai.APITimeoutError, openai.AuthenticationError, openai.BadRequestError)):
                raise LlmError(name) from None  # 원래 오류에는 문서 내용이 들어 있을 수 있어 이어 붙이지 않는다


def ask_stream[T: BaseModel](system: str, user: str, shape: type[T], effort: str, timeout: float) -> Generator[str, None, tuple[T, Usage]]:
    """정해진 모양으로 받되 출력 텍스트 조각(JSON)을 실시간으로 내보낸다. 이미 조각을 내보낸 뒤 실패하면 중복 방지를 위해 재시도하지 않는다"""
    if not config.OPENAI_API_KEY or not config.OPENAI_MODEL:
        raise LlmError("설정 없음: OPENAI_API_KEY, OPENAI_MODEL")
    start = time.monotonic()
    for last in (False, True):
        left = timeout - (time.monotonic() - start)
        yielded = False
        try:
            with _client().with_options(timeout=max(left, 1)).responses.stream(
                model=config.OPENAI_MODEL,
                input=[{"role": "system", "content": system}, {"role": "user", "content": mask(user)}],
                text_format=shape,
                reasoning={"effort": effort},
                max_output_tokens=60_000,
                store=False,
            ) as stream:
                for event in stream:
                    # OpenAI의 timeout은 조각 사이의 간격만 재서, 전체 시간은 여기서 확인한다
                    if time.monotonic() - start > timeout:
                        raise LlmError("시간 초과")
                    if event.type == "response.output_text.delta" and event.delta:
                        yielded = True
                        yield event.delta
                r = stream.get_final_response()
            if r.output_parsed is None:
                raise ValueError(r.status)
            return r.output_parsed, Usage(
                model=config.OPENAI_MODEL, inputTokens=r.usage.input_tokens, outputTokens=r.usage.output_tokens,
                latencyMs=round((time.monotonic() - start) * 1000))
        # 받는 도중 연결이 끊기면 openai 오류로 바뀌지 않고 httpx 오류가 그대로 온다
        except (openai.OpenAIError, httpx.HTTPError, ValueError, RuntimeError) as e:
            name = type(e).__name__
            log.warning("LLM 스트림 실패: %s", name)
            if last or yielded or isinstance(e, (openai.APITimeoutError, httpx.TimeoutException, openai.AuthenticationError, openai.BadRequestError)):
                raise LlmError(name) from None
