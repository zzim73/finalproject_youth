"""단계끼리 주고받는 값의 모양"""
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


class ChoiceResult(StrEnum):
    """출처 고르기의 결과. 고른 출처가 없을 때 검색을 건너뛸지(없음) 전체에서 찾을지(읽지 못함)를 가른다"""
    CHOSEN = "고름"
    NONE = "없음"   # LLM에 보여 주고 되받는 말
    UNREADABLE = "읽지 못함"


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


class Message(BaseModel):
    role: Role
    content: str


class RagInput(BaseModel):
    question: str = Field(min_length=1)
    profile: Profile = Profile()
    history: list[Message] = []
    today: date


class EvalCase(RagInput):
    id: str


class SearchQuery(BaseModel):
    text: str
    input_tokens: int = 0
    output_tokens: int = 0


class SourceChoice(BaseModel):
    groups: list[SourceGroup]
    result: ChoiceResult
    input_tokens: int
    output_tokens: int


class Round(BaseModel):
    item_id: str
    start: date
    end: date | None


class DocMeta(BaseModel):
    apply_end: date | None = None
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
    item_ids: list[str]   # Spring이 이 값으로 공고를 찾아 자격을 판정한다
    title: str
    url: str | None
    text: str
    rounds: list[Round]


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
    input_tokens: int
    output_tokens: int


class RunRecord(BaseModel):
    """평가 결과 한 줄"""
    id: str
    query: str | None = None   # 다시 쓴 글은 실행마다 달라질 수 있어, 남겨야 검색 결과가 바뀐 이유를 찾을 수 있다
    sources: list[SourceGroup] = []   # 틀렸을 때 출처 선택 탓인지 검색 탓인지 가린다
    source_choice: ChoiceResult | None = None   # sources가 빈 이유: 없음이면 검색을 건너뛴 것, 읽지 못함이면 전체에서 찾은 것
    retrieved: list[str] = []
    cited: list[str] = []
    answer: str | None = None
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    error: str | None = None
