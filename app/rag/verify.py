"""답 검증: 답에 쓴 금액, 날짜, 문서 번호가 LLM에 준 글에 실제로 있는지 코드로 비교한다"""
import re
from datetime import date, timedelta
from enum import StrEnum

from pydantic import BaseModel

CITATION = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
NUMBER = r"\d[\d,]*(?:\.\d+)?"
MONEY = re.compile(rf"(?:{NUMBER}|(?<![가-힣\d])(?=[십백천만억]+\s?원))(?:\s?[십백천만억]+(?:\s?{NUMBER}(?=\s?[십백천만억원]))?)*(\s?원)?")
MONEY_RANGE = re.compile(rf"({NUMBER})\s?([십백천만억]*)\s?원?\s?[~∼～\-–/]\s?({NUMBER}\s?([십백천만억]*)\s?원)")   # "30~50만원"의 30은 30만원이다
MONEY_PART = re.compile(rf"({NUMBER})|([십백천만억])")
SMALL = {"십": 10, "백": 100, "천": 1000}
BIG = {"만": 10_000, "억": 100_000_000}
COUNT = re.compile(r"(\d+)\s?(개월|년|회|번|명|주|일)")
PERCENT = re.compile(r"(\d+(?:\.\d+)?)(?=\s?%|\s?[~∼～\-–]\s?\d+(?:\.\d+)?\s?%)")   # "6~12%"의 6도 비율이다
MONTHS = 12
# 계산했다는 말이 있는 줄에서만 계산값을 받아 준다. 늘 받아 주면 틀린 금액도 다른 금액의 합이나 차와 우연히 맞아 놓친다
CALCULATED = re.compile(r"합치|합하|합계|합쳐|더하|더해|곱|×|모두|총|초과|차이|넘|적으|많|크|커|이면|저축하면|납입하면|모으면|넣|계산|수준|약 ")
ASKED_SUM = re.compile(r"합치|합하|합계|합쳐|더하|총|차이|계산")   # "잔금까지 합치면 얼마야?"라고 물었으면 답의 줄마다 그 말이 없어도 계산한 값이다
ROUNDING = 0.02   # "약 2만 3천원"처럼 줄여 쓴 계산값까지 맞는 것으로 본다
BIRTH_YEARS_AGO = 15   # 이보다 오래된 해의 날짜는 "만 34세 이하(1991년생부터)"처럼 나이를 풀어 쓴 것이다. 공고 기간이 아니라서 보지 않는다
MIN_BARE_WON = 1000   # 원문에는 "수강료: 35,000"처럼 '원' 없이 적은 금액이 있다. 이보다 작은 수는 나이나 개수일 때가 많다

SEP = r"\s?[.\-/년월]\s?"
FULL_DATE = re.compile(rf"(?<!\d)(\d{{4}}|\d{{2}}){SEP}(\d{{1,2}})(?:{SEP}(\d{{1,2}}))?(?!\d)")
COMPACT_DATE = re.compile(r"(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)")
SHORT_DATE = re.compile(r"(?<![\d.])(\d{1,2})\s?(?:월|[./])\s?(\d{1,2})(?![\d%억만천점])")
KOREAN_DATE = re.compile(r"(?:(\d{4})년\s?)?(?<!\d)(\d{1,2})월(?:\s?(\d{1,2})(?:일|(?=\s?[~∼～\-–,·]\s?\d{1,2}일)))?")   # "1월 2~3일"의 2도 날이다
NEXT_DAY = re.compile(r"\s?(?:\([월화수목금토일]\))?\s?(?:[~∼～\-–,·/]|부터|와|과|및)\s?(\d{1,2})일(?!\s?(?:간|동안|남|이내|이상|이하))")   # "1월 5일~9일"의 9일은 1월이다
NEAR = re.compile(r"이번 ?주|다음 ?주|주말|모레|글피|째 ?주")   # "이번 주말(1월 2~3일)"이나 "1월 둘째 주(11~17일)"처럼 달력에서 센 날짜는 공고에 없다
NEAR_DAYS = 31
DAYS_LEFT = re.compile(r"(\d+)일\s?남")


class Problem(StrEnum):
    """값은 다시 쓰게 할 때 LLM에 보여 주는 말"""
    AMOUNT = "문서에 없는 금액"
    DATE = "문서에 없는 날짜"
    DAYS_LEFT = "마감일과 맞지 않는 남은 날수"
    NUMBER = "없는 문서 번호"


class Issue(BaseModel):
    problem: Problem
    value: str   # 답에 적힌 그대로
    line: str
    calculated: bool = False   # 계산한 금액으로 보인다. 여러 번 곱하고 더한 값은 코드가 맞는지 다 따라가지 못한다


class Day(BaseModel, frozen=True):
    """글에 적힌 만큼만 채운다. "12월 31일"이면 연도가, "2027년 3월"이면 날이 빈다"""
    year: int | None
    month: int
    day: int | None


class Basis(BaseModel):
    """답을 견줄 글. 어디에서 온 글인지에 따라 믿는 정도가 달라 나눠 둔다"""
    documents: list[str]   # LLM에 준 문서. 번호 순서대로
    given: str   # 기준 날짜, 프로필, 찾은 범위
    asked: str   # 이 사람이 이번과 앞에서 한 말
    earlier: str   # 앞 답들. 다른 공고의 값이 섞여 있어 번호가 없는 줄에만 쓴다
    today: date


class Facts(BaseModel):
    amounts: set[int]
    times: set[int]   # 개월, 회처럼 금액에 곱할 수 있는 수
    percents: set[float]
    days: set[Day]


def to_won(text: str) -> int:
    """"1억 2,345만원", "3천5백만원", "2.4억원"을 원 단위 수로"""
    total = section = number = 0.0
    for digits, unit in MONEY_PART.findall(text):
        if digits:
            number = float(digits.replace(",", ""))
        elif unit in SMALL:
            section += (number or 1) * SMALL[unit]
            number = 0
        else:
            total += (section + number or 1) * BIG[unit]
            section = number = 0
    return round(total + section + number)


def range_starts(text: str) -> dict[str, int]:
    """범위의 앞 금액. 단위가 뒤에만 적혀 있으면 뒤의 단위를 붙인다"""
    return {m[0]: to_won(m[1] + (m[2] or m[4])) for m in MONEY_RANGE.finditer(text)}


def written_amounts(line: str) -> dict[str, int]:
    """답이 말한 금액. '원'이 붙은 것만 봐서 "2만 명"이나 "만 19세"를 금액으로 읽지 않는다"""
    return {m[0].strip(): to_won(m[0]) for m in MONEY.finditer(line) if m[1] and m[0][0].isdigit()} | range_starts(line)


def valid(month: int, day: int | None) -> bool:
    return 1 <= month <= 12 and (day is None or 1 <= day <= 31)


def written_days(line: str) -> dict[str, Day]:
    """답이 말한 날짜"""
    found: dict[str, Day] = {}
    for m in KOREAN_DATE.finditer(line):
        year, month, day = int(m[1]) if m[1] else None, int(m[2]), int(m[3]) if m[3] else None
        # "3월"뿐이면 "1월분", "매년 3월쯤"처럼 날짜가 아닌 말이 많아 연도나 날이 있을 때만 본다
        if not valid(month, day) or year is None and day is None:
            continue
        found[m[0]] = Day(year=year, month=month, day=day)
        end = m.end()
        while day and (following := NEXT_DAY.match(line, end)):
            found[f"{month}월 {following[1]}일"] = Day(year=year, month=month, day=int(following[1]))
            end = following.end()
    for m in re.finditer(r"(?<!\d)(\d{4})[.\-]\s?(\d{1,2})[.\-]\s?(\d{1,2})(?!\d)", line):
        if valid(int(m[2]), int(m[3])):
            found[m[0]] = Day(year=int(m[1]), month=int(m[2]), day=int(m[3]))
    return found


def read_facts(source: str) -> Facts:
    """원문의 금액과 날짜. 공고마다 적는 법이 달라, 맞는 답을 틀렸다고 하지 않도록 넉넉하게 읽는다"""
    amounts = {to_won(m[0]) for m in MONEY.finditer(source) if m[1] or re.search("[만억천]", m[0]) or to_won(m[0]) >= MIN_BARE_WON}
    days = set(written_days(source).values())
    for m in [*FULL_DATE.finditer(source), *COMPACT_DATE.finditer(source)]:
        year = int(m[1]) if len(m[1]) == 4 else 2000 + int(m[1])
        days.add(Day(year=year, month=int(m[2]), day=int(m[3]) if m[3] else None))
    days |= {Day(year=None, month=int(m[1]), day=int(m[2])) for m in SHORT_DATE.finditer(source)}
    counts = [(int(n), unit) for n, unit in COUNT.findall(source)]
    return Facts(
        amounts=amounts | set(range_starts(source).values()), days=days,
        times={n for n, _ in counts} | {n * MONTHS for n, unit in counts if unit == "년"},
        percents={float(p) for p in PERCENT.findall(source)} - {0},
    )


def user_amounts(text: str) -> set[int]:
    """"보증금 1000에 월세 55"처럼 단위 없이 말한 금액은 만원으로도 읽는다"""
    return {int(n.replace(",", "")) * BIG["만"] for n in re.findall(r"\d[\d,]*", text)}


def is_calculated(text: str, asked: str) -> bool:
    return bool(CALCULATED.search(text) or ASKED_SUM.search(asked))


def is_derived(won: int, text: str, asked: str, facts: Facts) -> bool:
    """원문의 금액을 더하고, 빼고, 곱한 값인가. "계약금과 잔금을 합치면"처럼 맞게 계산한 답을 틀렸다고 하지 않는다"""
    line = read_facts(text)
    calculated = is_calculated(text, asked)
    bases = facts.amounts | line.amounts - {won}
    if calculated and any(won - a in bases or won + a in bases for a in bases if a):
        return True
    if calculated:
        # "보증금과 1년치 월세를 합치면", "10만원씩 둘이 3년 모으면"처럼 곱하고 더한 값
        times = line.times | read_facts(asked).times | {MONTHS}
        products = {a * t for a in bases for t in times}
        if any(won - p in bases for p in products) or any(won % t == 0 and won // t - a in bases for t in times if t for a in bases):
            return True
    if any(a * t == won for a in bases for t in line.times | ({MONTHS} if calculated else set())):
        return True
    return any(abs(won - v) <= ROUNDING * v for a in bases if a for p in line.percents | (facts.percents if calculated else set()) for v in (a * p / 100, a * 100 / p))


def has_day(day: Day, facts: Facts) -> bool:
    return any(
        day.month == d.month and (day.day is None or day.day == d.day) and (None in (day.year, d.year) or day.year == d.year)
        for d in facts.days
    )


def is_near(day: Day, line: str, today: date) -> bool:
    """공고가 아니라 달력에서 센 가까운 날짜인가"""
    return bool(NEAR.search(line)) and any(
        has_day(day, Facts(amounts=set(), times=set(), percents=set(), days={Day(year=d.year, month=d.month, day=d.day)}))
        for d in (today + timedelta(days=n) for n in range(NEAR_DAYS + 1))
    )


def join(facts: list[Facts]) -> Facts:
    return Facts(
        amounts=set().union(*(f.amounts for f in facts)), days=set().union(*(f.days for f in facts)),
        times=set().union(*(f.times for f in facts)), percents=set().union(*(f.percents for f in facts)),
    )


def verify(text: str, basis: Basis) -> list[Issue]:
    documents, today = basis.documents, basis.today
    known = [read_facts(d) for d in documents]
    earlier = read_facts(basis.earlier)
    said = read_facts(f"{basis.given}\n{basis.asked}")
    said.amounts |= user_amounts(basis.asked)
    issues: list[Issue] = []
    for line in filter(str.strip, text.splitlines()):
        groups = CITATION.findall(line)
        numbers = {int(n) for group in groups for n in group.split(",")}
        issues += [Issue(problem=Problem.NUMBER, value=f"[{n}]", line=line) for n in sorted(numbers)
                   if not 1 <= n <= len(documents) and not any(f"[{n}]" in d for d in documents)]   # "[261215] 공고"처럼 제목에 든 수는 번호가 아니다
        cited = [known[n - 1] for n in numbers if 1 <= n <= len(documents)]
        # 번호가 있는 줄은 그 문서하고만 견준다. 다른 공고의 금액이나 마감일을 옮겨 적은 것도 틀린 답이다
        facts = join([*(cited or [*known, earlier]), said])
        plain = CITATION.sub("", line)
        # "이번 주말 전시"라는 질문에 "1월 2~3일에 하는 것이에요"라고 답하면 줄에는 주말이라는 말이 없다. 공고를 댄 줄에는 질문까지 보지 않는다
        issues += [Issue(problem=Problem.AMOUNT, value=v, line=line, calculated=is_calculated(plain, basis.asked)) for v, won in written_amounts(plain).items()
                   if won not in facts.amounts and not is_derived(won, plain, basis.asked, facts)]
        issues += [Issue(problem=Problem.DATE, value=v, line=line) for v, day in written_days(plain).items()
                   if not (day.year and day.year < today.year - BIRTH_YEARS_AGO) and not has_day(day, facts) and not is_near(day, plain if cited else plain + basis.asked, today)]
        for m in DAYS_LEFT.finditer(plain):
            end = today + timedelta(days=int(m[1]))
            if not has_day(Day(year=end.year, month=end.month, day=end.day), facts):
                issues.append(Issue(problem=Problem.DAYS_LEFT, value=m[0], line=line))
    return issues
