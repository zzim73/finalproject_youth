"""답 아래 공고 카드. LLM이 쓴 글이 아니라 공고에 적힌 값만 보여 주고, 값이 없는 줄은 뺀다"""
import re
from datetime import date
from enum import StrEnum

from pydantic import BaseModel

from .schemas import SearchHit, Source

SOON_DAYS = 7
MAX_PLACES = 3
MAX_LINE = 120   # 화면은 두 줄까지만 보여 준다. 더 보내도 보이지 않는다
DAY = re.compile(r"(\d{4})년 (\d+)월 (\d+)일")
MONEY = re.compile(r"\d[\d,.]*\s*(?:[십백천만억]+\s*)?원(?!문|칙|서|격|하|활|금|인|룸)")
# "연소득 5,000만원 이하"는 받는 돈이 아니라 자격이고, "월 30만원 → 월 35만원 증액"은 지난 일이다
NOT_BENEFIT = re.compile(r"소득|재산|자산|매출|예산|사\s*업\s*비|개소당|이하인|초과|미만|증액|확대")
BULLET = re.compile(r"^[^0-9A-Za-z가-힣(]+")
MORE_RULES = re.compile(r"^(?:추가 자격|참여 제한|소득 조건|지원 자격|전공|특화 분야|결혼): ", re.MULTILINE)
HAS_MORE_RULES = "그 밖의 조건은 공고 확인"
ALWAYS, CLOSED = "상시 신청", "신청 마감"


class Label(StrEnum):
    BENEFIT = "지원"
    PRICE = "금액"
    DEPOSIT = "보증금"
    RENT = "월 임대료"
    TUITION = "훈련비"
    FEE = "요금"
    APPLY = "신청 기간"
    PERIOD = "기간"
    RULES = "자격"
    TARGET = "대상"
    KIND = "훈련 유형"
    PLACE = "장소"
    REGION = "지역"
    WORK = "근무"


class Tone(StrEnum):
    OPEN = "open"
    SOON = "soon"
    CLOSED = "closed"
    CHECK = "check"   # 데이터만으로는 받는 중인지 알 수 없다


class Fact(BaseModel):
    label: Label
    value: str


class Status(BaseModel):
    text: str
    tone: Tone


class Card(BaseModel):
    status: Status
    facts: list[Fact]


def line(text: str, name: str) -> str:
    found = re.search(rf"^{name}: (.+)$", text, re.MULTILINE)
    return found[1].strip() if found else ""


def benefit(text: str) -> str:
    """지원 내용에서 금액이 적힌 첫 줄. 첫 줄은 "추진근거" 같은 제목일 때가 많다"""
    _, found, rest = text.partition("\n지원 내용: ")
    body = re.split(r"\n(?:신청 기간|신청 방법|나이|추가 자격|학력|취업 상태|제출 서류|심사|참여 제한|소득|소득 조건|전공|특화 분야|결혼): ", rest)[0]
    return BULLET.sub("", next((x for x in body.split("\n") if MONEY.search(x) and not NOT_BENEFIT.search(x)), "")) if found else ""


def places(text: str) -> str:
    names = [x for x in line(text, "(?:근무)?지역").split(", ") if x]
    return ", ".join(names) if len(names) <= MAX_PLACES else f"{', '.join(names[:MAX_PLACES])} 외 {len(names) - MAX_PLACES}곳"


def between(start: date, end: date | None) -> str:
    """같은 해면 뒤의 연도를 빼고, 하루짜리 행사는 한 번만 적는다"""
    first = f"{start.year}년 {start.month}월 {start.day}일"
    if end is None:
        return f"{first}부터"
    if start == end:
        return first
    return f"{first} ~ {'' if start.year == end.year else f'{end.year}년 '}{end.month}월 {end.day}일"


def period(text: str) -> str:
    value = line(text, "(?:신청|접수|행사) 기간")
    days = [date(*map(int, d)) for d in DAY.findall(value)]
    # "2026. 9. 1.(화) 09:00 ~"처럼 다르게 적힌 것은 고치지 않고 그대로 보여 준다
    return between(*days) if " ~ " in value and len(days) == 2 else value


def status(hit: SearchHit, today: date) -> Status:
    if hit.source is Source.TRAINING:
        # 모집 마감일은 데이터에 없다
        return Status(text="이미 시작", tone=Tone.CLOSED) if hit.started else Status(text="모집 확인 필요", tone=Tone.CHECK)
    value, event = line(hit.text, "(?:신청|접수|행사) 기간"), hit.source is Source.CULTURE
    if value == ALWAYS:
        return Status(text=ALWAYS, tone=Tone.OPEN)
    if value == CLOSED:
        return Status(text="마감", tone=Tone.CLOSED)
    days = [date(*map(int, d)) for d in DAY.findall(value)]
    if not days or value.endswith("부터"):
        return Status(text="기간 확인 필요", tone=Tone.CHECK)
    left = (days[-1] - today).days
    if left < 0:
        return Status(text="끝남" if event else "마감", tone=Tone.CLOSED)
    if len(days) > 1 and days[0] > today:
        return Status(text="예정" if event else "접수 예정", tone=Tone.OPEN)
    if left == 0:
        return Status(text="오늘까지" if event else "오늘 마감", tone=Tone.SOON)
    if left <= SOON_DAYS:
        return Status(text=f"{left}일 남음", tone=Tone.SOON)
    return Status(text="진행 중" if event else "접수 중", tone=Tone.OPEN)


def rules(text: str, *names: str) -> str:
    found = [value for name in names if (value := line(text, name))]
    return " · ".join([*found, *([HAS_MORE_RULES] if MORE_RULES.search(text) else [])])


def card(hit: SearchHit, today: date) -> Card:
    text = hit.text
    if hit.source is Source.POLICY:
        rows = [(Label.BENEFIT, benefit(text)), (Label.APPLY, "" if line(text, "신청 기간") in (ALWAYS, CLOSED) else period(text)),
                (Label.RULES, rules(text, "나이", "학력", "취업 상태", "소득")), (Label.REGION, places(text))]
    elif hit.source is Source.RECRUIT:
        rows = [(Label.APPLY, period(text)), (Label.WORK, " · ".join(x for x in (places(text), line(text, "고용형태")) if x)),
                (Label.RULES, rules(text, "구분", "학력"))]
    elif hit.source is Source.TRAINING:
        first = hit.rounds[0] if hit.rounds else None
        when = between(first.start, first.end) if first else ""
        others = f"다른 회차 {len(hit.rounds) - 1}개" if len(hit.rounds) > 1 else ""
        rows = [(Label.TUITION, line(text, "훈련비")), (Label.PERIOD, " · ".join(x for x in (when, line(text, "수업"), others) if x)),
                (Label.PLACE, " · ".join(x for x in (line(text, "훈련기관"), places(text)) if x)), (Label.KIND, line(text, "훈련 유형"))]
    elif hit.source is Source.CULTURE:
        rows = [(Label.FEE, line(text, "요금")), (Label.PERIOD, period(text)), (Label.PLACE, line(text, "장소")), (Label.TARGET, line(text, "이용 대상"))]
    else:
        price = " · ".join(f"{name} {value}" for name in ("계약금", "중도금", "잔금") if (value := line(text, name)))
        rows = [(Label.DEPOSIT, line(text, "보증금")), (Label.RENT, line(text, "월 임대료")), (Label.PRICE, price),
                (Label.APPLY, period(text)), (Label.REGION, places(text))]
    return Card(status=status(hit, today), facts=[Fact(label=label, value=value if len(value) <= MAX_LINE else value[:MAX_LINE] + "…") for label, value in rows if value])
