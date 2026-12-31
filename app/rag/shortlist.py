"""넓은 목록 질문("지원 가능한 채용공고 알려줘"): 접수 중인 공고 전체에서 안 맞는 것을 뺀 뒤 앞의 몇 개를 고른다.
비슷한 글 10개를 먼저 뽑으면, 찾는 직무나 주제가 없는 질문에서는 맞는 공고가 그 안에 들지 못한다"""
import re
from collections import Counter
from enum import StrEnum

from pydantic import BaseModel

from .conditions import unmet_conditions
from .schemas import Condition, Eligibility, Profile, RagInput, Role, SchoolStatus, SearchHit, Sido, Source, SpecialCondition, Verdict

SHOWN = 10
NOT_LETTER = re.compile(r"[^0-9A-Za-z가-힣]")
# 프로필에는 면허 칸이 없어 맞는지 알 수 없다. 빼지 않고 뒤로만 보낸다
LICENSED = re.compile(r"(?<!운전)(?<!운전 )면허|전문의|전공의|촉탁의|수의사|약사|간호사")
FOR_DISABLED = re.compile(r"장애인(?!\s?고용)")   # "장애인고용공단"은 기관 이름이다
SCHOOL_LINE = re.compile(r"^학력: (.+)$", re.MULTILINE)
CAREER_ONLY = re.compile(r"^구분: 경력$", re.MULTILINE)
REGION_LINE = re.compile(r"^(?:근무)?지역: (.+)$", re.MULTILINE)
# 낮은 학력부터. 공고가 여럿을 적었으면 가장 낮은 것만 넘으면 된다
LEVELS = ["고졸", "대졸(2~3년)", "대졸(4년)", "석사", "박사"]
BACHELOR, HIGHEST = LEVELS.index("대졸(4년)"), len(LEVELS) - 1
# 이 사람이 갖췄을 수 있는 가장 높은 학력. 애매하면 높게 보아 맞는 공고를 놓치지 않게 한다. 없는 값은 가리지 않는다
MY_LEVEL: dict[SchoolStatus, int] = {
    SchoolStatus.BELOW_HIGH_SCHOOL: -1, SchoolStatus.IN_HIGH_SCHOOL: -1, SchoolStatus.HIGH_SCHOOL_EXPECTED: 0,
    SchoolStatus.HIGH_SCHOOL_GRADUATE: 0, SchoolStatus.IN_COLLEGE: 0, SchoolStatus.COLLEGE_EXPECTED: BACHELOR,
    SchoolStatus.COLLEGE_GRADUATE: BACHELOR, SchoolStatus.POSTGRADUATE: HIGHEST,
}
KIND = {
    Source.POLICY: "정책", Source.RECRUIT: "채용", Source.TRAINING: "훈련", Source.CULTURE: "문화행사",
    Source.HOUSING_RENT: "주택", Source.HOUSING_SALE: "주택",
}


# 채용의 근무지역은 자격이 아니라 일하는 곳이다. 사는 곳과 달라도 빼지 않고, 같은 권역을 먼저 보여 주는 데만 쓴다
AREAS = [{"서울", "인천", "경기"}, {"대전", "세종", "충북", "충남"}, {"광주", "전북", "전남"}, {"대구", "경북"}, {"부산", "울산", "경남"}]
EVERYWHERE = re.compile(r"전국|그 밖의 지역")


class Barrier(StrEnum):
    """목록에서 뺀 이유. LLM이 이 말 그대로 알려 준다"""
    SCHOOL = "학력"
    CAREER = "신입을 뽑지 않는 경력직"
    DISABLED = "장애인 전형"
    CHECKED = "나이나 지역 같은 신청 자격"


CHANGEABLE = {Barrier.SCHOOL: Condition.SCHOOL, Barrier.CAREER: Condition.CAREER}


class Shortlist(BaseModel):
    hits: list[SearchHit]
    note: str = ""   # LLM에 알려 줄 전체 건수와 고른 방법. 넓은 목록 질문이 아니면 비어 있다
    left: int = 0   # 아직 보여 주지 않은 공고 수
    blocked: set[Condition] = set()   # 바꾸면 뺀 공고가 다시 들어올 수 있는 조건


def barrier(hit: SearchHit, profile: Profile, unmet: set[str]) -> Barrier | None:
    """확실히 신청할 수 없는 이유. Spring의 판정은 채용의 학력과 경력을 보지 않아 여기서 본다"""
    if all(i in unmet for i in hit.item_ids):
        return Barrier.CHECKED
    if hit.source is not Source.RECRUIT:
        return None
    school = SCHOOL_LINE.search(hit.text)
    names = [part.strip() for part in school[1].split(",")] if school else []
    # "제한없음"이나 "중졸이하"가 섞여 있으면 누구나 지원할 수 있다
    levels = [LEVELS.index(name) for name in names] if all(name in LEVELS for name in names) else []
    if levels and profile.schoolStatus in MY_LEVEL and MY_LEVEL[profile.schoolStatus] < min(levels):
        return Barrier.SCHOOL
    if CAREER_ONLY.search(hit.text) and profile.hasWorkHistory is False:
        return Barrier.CAREER
    special = profile.specialConditions
    if special is not None and SpecialCondition.DISABLED not in special and FOR_DISABLED.search(hit.title):
        return Barrier.DISABLED
    return None


def distance(hit: SearchHit, sido: Sido | None) -> int:
    """0은 사는 시·도나 전국, 1은 같은 권역, 2는 그보다 먼 곳"""
    region = REGION_LINE.search(hit.text)
    if not sido or not region or sido in region[1] or EVERYWHERE.search(region[1]):
        return 0
    return 1 if any(sido in area and any(name in region[1] for name in area) for area in AREAS) else 2


def shortlist(request: RagInput, hits: list[SearchHit], verdicts: list[Verdict]) -> Shortlist:
    if not hits or hits[0].open_total is None:
        return Shortlist(hits=hits)
    unmet = {v.item_id for v in verdicts if v.status is Eligibility.UNMET}
    barriers = {h.doc_id: barrier(h, request.profile, unmet) for h in hits}
    able = [h for h in hits if not barriers[h.doc_id]]
    told = NOT_LETTER.sub("", " ".join(m.content for m in request.history if m.role is Role.ASSISTANT))
    fresh = [h for h in able if NOT_LETTER.sub("", h.title) not in told]   # "더 보기"에서 앞에 말한 것을 되풀이하지 않게

    def licensed(hit: SearchHit) -> bool:
        return hit.source is Source.RECRUIT and bool(LICENSED.search(hit.text))

    ordered = sorted(fresh, key=lambda h: (licensed(h), distance(h, request.profile.regionSido)))   # 같은 조건이면 검색 순위를 지킨다
    totals = {KIND[h.source]: h.open_total for h in hits}
    lines = [f"지금 신청할 수 있는 공고는 {', '.join(f'{kind} {n:,}건' for kind, n in totals.items())}이다."]
    first = len(fresh) == len(able)   # 이어 보는 중이면 왜 뺐는지는 이미 말했다
    if first and len(able) < len(hits):
        reasons = Counter(b for b in barriers.values() if b)
        lines.append(f"이 중 {len(hits) - len(able)}건은 이 사람과 맞지 않아 뺐다({', '.join(f'{b} {n}건' for b, n in reasons.most_common())}).")
    if first and (n := sum(map(licensed, able))):
        lines.append(f"{n}건은 의사, 간호사 같은 면허나 전문 자격이 필요해 뒤로 미뤘다.")
    if any(h.source is Source.RECRUIT for h in hits):
        lines.append("채용의 근무지역은 일하는 곳이지 자격이 아니다. 사는 곳과 달라도 맞지 않는다고 하지 않는다. 가까운 곳부터 놓았으니 먼 곳도 근무지역을 밝혀 넷을 채운다.")
    shown = ordered[:SHOWN]
    lines.append(f"아래 문서는 그 가운데 아직 말하지 않은 것 중 앞의 {len(shown)}건이다." + (" 나머지는 '더 보기'를 누르면 이어서 나온다." if len(ordered) > len(shown) else ""))
    out = {i for h in hits if barriers[h.doc_id] is Barrier.CHECKED for i in h.item_ids}
    blocked = unmet_conditions([v for v in verdicts if v.item_id in out])
    blocked |= {condition for b, condition in CHANGEABLE.items() if b in barriers.values()}
    return Shortlist(hits=shown, note="\n".join(lines), left=len(ordered) - len(shown), blocked=blocked)
