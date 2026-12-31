"""출처 고르기: 질문을 보고 어느 출처에서 찾을지 LLM이 정한다. 문서 점수는 매기지 않는다"""
from .llm import chat
from .schemas import ChoiceResult, Message, Role, SourceChoice, SourceGroup

WIDE = "목록"
KEYWORDS = "검색어:"
MAX_GROUPS = 3   # 출처마다 보장하는 자리를 합쳐도 넘겨줄 문서 수(TOP_K)를 넘지 않는 수

SYSTEM = f"""너는 질문을 보고 어느 자료에서 찾을지 고르는 도구야.

[자료]
- {SourceGroup.POLICY}: 정부·지자체의 청년 지원 제도. 일자리, 주거, 교육, 금융, 복지, 문화 분야의 지원금, 대출, 서비스, 프로그램
- {SourceGroup.RECRUIT}: 기관의 직원·인턴 채용공고
- {SourceGroup.TRAINING}: 학원 등 훈련기관의 직업훈련 과정
- {SourceGroup.CULTURE}: 공연, 전시, 축제, 체험 같은 개별 문화행사
- {SourceGroup.HOUSING}: 공공임대·공공분양 주택의 모집 공고

[규칙]
- 답이 있을 만한 자료를 관련이 큰 순서로 고른다. 분명하면 하나만, 애매하면 {MAX_GROUPS}개까지 고른다.
- 같은 분야라도 지원 제도를 찾는지, 개별 공고·과정·행사를 찾는지 구분한다. 둘 다일 수 있으면 둘 다 고른다.
- 혜택을 직접 묻지 않아도 힘들거나 막막한 처지를 말하면 {SourceGroup.POLICY}을 고른다. 도울 제도가 있을 수 있다.
- 무엇을 배우거나 만들거나 해 보고 싶다고 말하면 {SourceGroup.TRAINING}을 빼지 않는다. 취미로 하는 것도 학원 과정이 있을 수 있다. 보거나 구경하고 싶다는 말은 여기에 들지 않는다.
- 자격증, 시험, 기술의 이름을 말하며 일정, 비용, 장소를 물으면 {SourceGroup.TRAINING}을 고른다. 혜택이라는 말이 없어도 그 과정을 찾는 것이다.
- 재미있는 일, 놀 거리, 쉬는 날 할 일, 갈 곳을 찾으면 {SourceGroup.CULTURE}를 고른다.
- 날씨나 주식처럼 어느 자료에도 답이 있을 수 없거나, 인사나 감사처럼 묻는 것이 없을 때만 {ChoiceResult.NONE}이라고 쓴다. 답이 있을지 애매하면 {ChoiceResult.NONE}이라고 하지 않고 가장 가까운 자료를 고른다.
- 직무, 분야, 주제, 이름, 목적을 하나도 말하지 않고 자료 전체에서 신청할 수 있는 것이나 목록을 보여 달라고 하면 자료 이름 뒤에 {WIDE}이라고 덧붙인다. 예: "지원 가능한 채용공고 알려줘"는 "{SourceGroup.RECRUIT}, {WIDE}". "간호사 채용", "월세 지원", "청년 대출", "빵 만들기"처럼 무엇을 찾는지 말했으면 붙이지 않는다. "영구임대 다 보여줘"처럼 "다"나 "전부"를 붙여 말해도 마찬가지다. "청년"은 모든 자료에 해당하는 말이라 주제로 보지 않는다. 학력, 나이, 경력만 말하고 일할 곳이나 갈 수 있는 회사를 물으면 직무는 말하지 않은 것이므로 "{SourceGroup.RECRUIT}, {WIDE}"으로 쓴다. 어디에서 일하고 싶은지 지역을 말했으면 붙이지 않는다. 어느 자료인지도 말하지 않았으면("전체 공고 목록 보여줘", "나한테 맞는 거 다 보여줘") {WIDE}만 쓴다.
- 첫 줄에는 자료 이름만 쉼표로 구분해 쓴다. {ChoiceResult.NONE}이면 여기서 끝낸다.
- 둘째 줄에는 "{KEYWORDS}"를 쓰고, 이 사람에게 필요한 공고의 제목이나 설명에 쓰일 만한 말을 다섯까지 쉼표로 구분해 쓴다. 공고는 일상말 대신 제도에서 쓰는 말로 적혀 있다. 예: "방세가 밀렸어요"는 "{KEYWORDS} 월세 지원, 주거비, 긴급복지, 임대료 체납". 질문에 없는 지역, 나이, 금액은 쓰지 않는다. 질문에 이름이 나온 공고를 찾는 것이면 그 이름만 쓴다.
- 질문에 답하지 않는다."""


def first_line(text: str) -> list[str]:
    """LLM이 쉼표를 빼고 "채용 목록"이라고 쓸 때도 있다. 자료 이름에는 띄어쓰기가 없어 둘 다로 나눈다"""
    return text.strip().partition("\n")[0].replace(",", " ").split() or [""]


def parse_keywords(text: str) -> str:
    return next((line.partition(KEYWORDS)[2].strip() for line in text.splitlines() if line.strip().startswith(KEYWORDS)), "")


def parse_groups(text: str) -> list[SourceGroup]:
    """아는 이름만 남긴다. 검색어에 "주택"이나 "정책"이 있어도 고른 자료로 보지 않게 첫 줄만 읽는다"""
    names = first_line(text)
    return [SourceGroup(name) for name in dict.fromkeys(names) if name in list(SourceGroup)][:MAX_GROUPS]


def is_wide(text: str) -> bool:
    return WIDE in first_line(text)


def choice_result(text: str) -> ChoiceResult:
    if parse_groups(text) or is_wide(text):
        return ChoiceResult.CHOSEN
    # 분명히 "없음"일 때만 검색을 건너뛴다. 잘못 건너뛰면 있는 혜택도 없다고 답하게 된다
    return ChoiceResult.NONE if first_line(text)[0].strip(" .") == ChoiceResult.NONE else ChoiceResult.UNREADABLE


def choose_sources(query: str) -> SourceChoice:
    reply = chat(SYSTEM, [Message(role=Role.USER, content=f"[질문]\n{query}")])
    return SourceChoice(
        groups=parse_groups(reply.text), result=choice_result(reply.text), wide=is_wide(reply.text), keywords=parse_keywords(reply.text),
        input_tokens=reply.input_tokens, output_tokens=reply.output_tokens,
    )
