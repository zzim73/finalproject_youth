"""단계끼리 주고받는 값의 모양"""
from collections.abc import Callable
from datetime import date
from enum import StrEnum

from pydantic import AliasChoices, BaseModel, ConfigDict, Field


class Source(StrEnum):
    POLICY = "policy"
    RECRUIT = "recruit"
    TRAINING = "training"
    CULTURE = "culture"
    HOUSING_RENT = "housing_rent"
    HOUSING_SALE = "housing_sale"


class SourceGroup(StrEnum):
    """LLM이 고르는 출처. 값은 LLM에 보여 주고 되받는 이름"""
    POLICY = "정책"
    RECRUIT = "채용"
    TRAINING = "훈련"
    CULTURE = "문화행사"
    HOUSING = "주택"


class Intent(StrEnum):
    """질문의 의도. 값은 LLM에 보여 주고 되받는 이름"""
    FIND = "찾기"
    LIST = "목록"   # 찾는 내용 없이 종류 전체를 훑어 달라는 질문
    TALK = "대화"   # 혜택과 무관한 말. 검색을 건너뛴다


class NextAction(StrEnum):
    """검색 결과를 본 뒤 할 일. 값은 LLM에 보여 주고 되받는 이름"""
    ANSWER = "답하기"
    RETRY = "다시 찾기"
    ASK = "되묻기"


class Role(StrEnum):
    # system이 없는 이유: 앞 대화에 system을 끼워 넣어 우리 원칙을 바꾸지 못하게
    USER = "user"
    ASSISTANT = "assistant"


class Eligibility(StrEnum):
    MET = "충족"
    UNMET = "미충족"
    NEEDS_CHECK = "확인 필요"


class Gender(StrEnum):
    MALE = "남성"
    FEMALE = "여성"


class Sido(StrEnum):
    SEOUL = "서울"
    BUSAN = "부산"
    DAEGU = "대구"
    INCHEON = "인천"
    GWANGJU = "광주"
    DAEJEON = "대전"
    ULSAN = "울산"
    SEJONG = "세종"
    GYEONGGI = "경기"
    GANGWON = "강원"
    CHUNGBUK = "충북"
    CHUNGNAM = "충남"
    JEONBUK = "전북"
    JEONNAM = "전남"
    GYEONGBUK = "경북"
    GYEONGNAM = "경남"
    JEJU = "제주"


class MaritalStatus(StrEnum):
    SINGLE = "미혼"
    MARRIED = "기혼"


class SchoolStatus(StrEnum):
    BELOW_HIGH_SCHOOL = "고졸 미만"
    IN_HIGH_SCHOOL = "고교 재학"
    HIGH_SCHOOL_EXPECTED = "고졸 예정"
    HIGH_SCHOOL_GRADUATE = "고교 졸업"
    IN_COLLEGE = "대학 재학"
    COLLEGE_EXPECTED = "대졸 예정"
    COLLEGE_GRADUATE = "대학 졸업"
    POSTGRADUATE = "석·박사"
    OTHER = "기타"


class SchoolType(StrEnum):
    HIGH_SCHOOL = "고등학교"
    JUNIOR_COLLEGE = "전문대"
    UNIVERSITY = "일반대"
    GRADUATE_SCHOOL = "대학원"
    NONE = "해당 없음"


class Major(StrEnum):
    HUMANITIES = "인문계열"
    SOCIAL = "사회계열"
    BUSINESS = "상경계열"
    SCIENCE = "이학계열"
    ENGINEERING = "공학계열"
    ARTS_SPORTS = "예체능계열"
    AGRICULTURE = "농산업계열"
    OTHER = "기타"


class JobStatus(StrEnum):
    UNEMPLOYED = "미취업자"
    EMPLOYED = "재직자"
    SHORT_TERM = "단기근로자"
    DAILY = "일용근로자"
    FREELANCER = "프리랜서"
    SELF_EMPLOYED = "자영업자"
    FOUNDER = "(예비)창업자"
    FARMER = "영농종사자"
    OTHER = "기타"


class MilitaryStatus(StrEnum):
    NONE = "해당 없음"
    BEFORE = "입대 전"
    SERVING = "복무 중"
    DISCHARGED = "전역"
    EXEMPT = "면제"


class SpecialCondition(StrEnum):
    BASIC_LIVELIHOOD = "기초생활수급자"
    SINGLE_PARENT = "한부모가정"
    DISABLED = "장애인"
    FARMER = "농업인"
    SMALL_BUSINESS = "중소기업"
    LOCAL_TALENT = "지역인재"


class Interest(StrEnum):
    JOB = "일자리"
    HOUSING = "주거"
    EDUCATION = "교육·훈련"
    WELFARE = "금융·복지"
    CULTURE = "문화"
    PARTICIPATION = "참여·교류"


class Profile(BaseModel):
    """Spring의 ProfileDto와 칸 이름·값이 같다. None은 "아직 모름". title은 LLM에 보여 줄 이름"""

    # 칸 이름이 어긋나면 값이 조용히 "모름"이 되어 버리므로 모르는 칸은 거부한다
    model_config = ConfigDict(extra="forbid")

    birthDate: date | None = None
    gender: Gender | None = Field(None, title="성별")
    regionSido: Sido | None = Field(None, title="사는 시·도")
    regionGu: str | None = Field(None, title="사는 구")
    maritalStatus: MaritalStatus | None = Field(None, title="결혼 여부")
    schoolStatus: SchoolStatus | None = Field(None, title="학력")
    schoolType: SchoolType | None = Field(None, title="학교 종류")
    major: Major | None = Field(None, title="전공")
    jobStatus: JobStatus | None = Field(None, title="취업 상태")
    hasWorkHistory: bool | None = Field(None, title="일한 경험")
    careerMonths: int | None = Field(None, title="경력(개월)")
    annualIncome: int | None = Field(None, title="연소득")
    militaryStatus: MilitaryStatus | None = Field(None, title="병역")
    specialConditions: list[SpecialCondition] | None = Field(None, title="특별 조건")
    interests: list[Interest] | None = Field(None, title="관심 분야")
    emailAlert: bool | None = None


class MedianIncome(StrEnum):
    UNDER_50 = "50% 이하"
    UNDER_100 = "50% 초과 100% 이하"
    UNDER_150 = "100% 초과 150% 이하"
    OVER_150 = "150% 초과"


class Household(BaseModel):
    """'다른 조건으로 확인하기'에서 그 대화에만 고른 가족·집 조건. 프로필에는 없고 저장하지도 않는다"""

    model_config = ConfigDict(extra="forbid")

    medianIncome: MedianIncome | None = Field(None, title="가구 소득(기준 중위소득 대비)")
    homeless: bool | None = Field(None, title="무주택")
    hasChildren: bool | None = Field(None, title="자녀")


class Condition(StrEnum):
    """화면에서 바꿀 수 있는 조건. 값은 Profile과 Household의 칸 이름과 같다"""
    BIRTH = "birthDate"
    REGION = "regionSido"
    SCHOOL = "schoolStatus"
    MAJOR = "major"
    JOB = "jobStatus"
    CAREER = "hasWorkHistory"
    MARITAL = "maritalStatus"
    INCOME = "annualIncome"
    MEDIAN_INCOME = "medianIncome"
    HOMELESS = "homeless"
    CHILDREN = "hasChildren"


class Message(BaseModel):
    role: Role
    content: str


class RagInput(BaseModel):
    question: str = Field(min_length=1)
    profile: Profile = Profile()
    household: Household = Household()
    history: list[Message] = []
    today: date


class EvalCase(RagInput):
    id: str


class Step(StrEnum):
    """답을 만드는 단계. 화면(frontend/ai/chat.js의 STEPS)이 이 값으로 안내 문구를 고른다"""
    UNDERSTAND = "understand"
    SEARCH = "search"
    REVIEW = "review"
    RETRY = "retry"
    JUDGE = "judge"   # 자격 판정은 Spring이 하므로 이 단계만 Spring이 알린다
    WRITE = "write"
    FIX = "fix"


Report = Callable[[Step], None]


def unreported(_: Step) -> None:
    """진행 상황을 볼 화면이 없을 때(평가, 점검) 쓴다"""


class ProfileField(StrEnum):
    """말 한마디로 바뀔 수 있는 프로필 칸. 값은 Profile의 칸 이름과 같다"""
    REGION_SIDO = "regionSido"
    REGION_GU = "regionGu"
    MARITAL = "maritalStatus"
    SCHOOL = "schoolStatus"
    JOB = "jobStatus"
    WORKED = "hasWorkHistory"
    CAREER = "careerMonths"
    INCOME = "annualIncome"
    MILITARY = "militaryStatus"


class ProfileChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: ProfileField
    value: str


class Understanding(BaseModel):
    """질의 이해 결과. LLM이 이 모양의 JSON으로 답한다"""

    # OpenAI의 JSON 모양 맞추기는 모르는 칸을 막고 모든 칸을 꼭 채우게 해야 켜진다. 그래서 기본값도 두지 않는다
    model_config = ConfigDict(extra="forbid")

    intent: Intent
    query: str   # 앞 대화 없이도 뜻이 통하는 검색할 글
    groups: list[SourceGroup]   # 비어 있으면 전체에서 찾는다
    keywords: list[str]   # 질문의 일상말을 공고에서 쓰는 말로 바꾼 것
    regions: list[str]
    regions_out: list[str]
    age: int | None
    profile_changes: list[ProfileChange]   # 뽑기만 하고 저장하지 않는다. 저장은 사용자가 버튼으로 확인한 뒤에만 한다


class NextStep(BaseModel):
    """검색 결과를 보고 고른 다음 행동. LLM이 이 모양의 JSON으로 답한다"""
    model_config = ConfigDict(extra="forbid")

    action: NextAction
    query: str   # 다시 찾기에서만. 조건을 푼 검색할 글
    groups: list[SourceGroup]
    keywords: list[str]
    regions: list[str]
    ask: str   # 되묻기에서만. 사용자에게 보여 줄 한 문장


class Round(BaseModel):
    item_id: str
    start: date
    end: date | None


class PolicyMeta(BaseModel):
    """같은 정책의 다른 해 공고를 찾는 데 쓰는 칸"""
    name: str
    regions: list[str]
    agency: str
    registered_year: int | None   # 번호에서 읽지 못하면 비운다


class DocMeta(BaseModel):
    apply_end: date | None = None
    policy: PolicyMeta | None = None   # 정책에만 있다
    rounds: list[Round] = []


class Document(BaseModel):
    """build_search_text가 만든 문서 중 검색에 쓰는 칸"""
    doc_id: str
    source: Source
    item_ids: list[str] = Field(min_length=1)
    text: str
    meta: DocMeta


class SearchHit(BaseModel):
    doc_id: str
    source: Source
    item_ids: list[str]   # Spring이 이 값으로 공고를 찾아 자격을 판정한다
    title: str
    url: str | None
    text: str
    rounds: list[Round]   # 훈련의 아직 시작하지 않은 회차. started면 이미 시작한 회차
    started: bool = False   # 모든 회차가 이미 시작한 훈련
    open_total: int | None = None   # 넓은 목록 질문에서 찾았으면, 같은 종류에서 지금 신청할 수 있는 공고 수
    has_forms: bool = False   # 지금 신청할 수 있고 제출할 서류 이름이 적힌 정책
    open: bool = False   # 지금 신청하거나 볼 수 있다
    widened: bool = False   # 맞는 공고가 없어 조건을 풀어 다시 찾은 것
    past_year: int | None = None   # 신청이 작년이나 그 전에 끝났고 새 공고가 없는 정책이면 끝난 해


class Found(BaseModel):
    """찾기 단계의 결과. ask가 있으면 답 대신 그 말로 되묻는다"""
    hits: list[SearchHit]
    ask: str | None = None
    understanding: Understanding | None = None   # 앞 답의 공고를 가리킨 질문이면 새로 찾지 않아 비어 있다
    next_step: NextStep | None = None
    input_tokens: int = 0
    output_tokens: int = 0


class ConditionResult(StrEnum):
    NO_LIMIT = "조건 없음"
    MET = "충족"
    UNMET = "미충족"
    NEEDS_CHECK = "확인 필요"


class ConditionCheck(BaseModel):
    """조건 하나의 판정. 칸 이름과 값이 Spring의 ConditionCheck와 같다"""
    condition: str   # 이름은 Spring이 정하고 여기서는 LLM에 보여 주기만 한다
    result: ConditionResult
    required: str | None = None
    mine: str | None = None
    reason: str
    evidence: str | None = None


class Verdict(BaseModel):
    """Spring 자격 판정 결과. Spring은 itemId·result라는 이름으로 보낸다"""
    item_id: str = Field(validation_alias=AliasChoices("item_id", "itemId"))
    status: Eligibility = Field(validation_alias=AliasChoices("status", "result"))
    checks: list[ConditionCheck] = []


class LlmReply(BaseModel):
    text: str
    input_tokens: int
    output_tokens: int


class Answer(BaseModel):
    text: str
    cited: list[SearchHit]
    personal: bool   # 내 정보를 알아야 더 정확히 답할 수 있는 질문. 화면이 비서로 가는 버튼을 보여 준다
    judged: bool   # 받을 수 있는지나 맞는 혜택을 알려 준 답. 서류나 날짜만 물은 답이면 False
    follow: str | None   # 이어서 물을 만한 질문. 마땅한 것이 없으면 None
    more: bool   # 질문에 맞는데 답에 쓰지 않은 공고가 남았다
    input_tokens: int
    output_tokens: int


class RunRecord(BaseModel):
    """평가 결과 한 줄"""
    id: str
    # 둘 다 실행마다 달라질 수 있어, 남겨야 틀린 이유가 질의 이해 탓인지 검색 탓인지 가린다
    understanding: Understanding | None = None
    next_step: NextStep | None = None
    retrieved: list[str] = []
    cited: list[str] = []
    answer: str | None = None
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    error: str | None = None
