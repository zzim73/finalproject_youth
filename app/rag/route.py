"""출처 고르기: 질문을 보고 어느 출처에서 찾을지 LLM이 정한다. 문서 점수는 매기지 않는다"""
from .llm import chat
from .schemas import ChoiceResult, Message, Role, SourceChoice, SourceGroup

WIDE = "목록"
MAX_GROUPS = 3   # 출처마다 보장하는 자리를 합쳐도 상위 10개를 넘지 않는 수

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
- 어느 자료와도 관련이 없으면 {ChoiceResult.NONE}이라고 쓴다.
- 직무, 분야, 주제, 이름, 목적을 하나도 말하지 않고 자료 전체에서 신청할 수 있는 것이나 목록을 보여 달라고 하면 자료 이름 뒤에 {WIDE}이라고 덧붙인다. 예: "지원 가능한 채용공고 알려줘"는 "{SourceGroup.RECRUIT}, {WIDE}". "간호사 채용", "월세 지원", "청년 대출", "빵 만들기"처럼 무엇을 찾는지 말했으면 붙이지 않는다. "청년"은 모든 자료에 해당하는 말이라 주제로 보지 않는다. 어느 자료인지도 말하지 않았으면("전체 공고 목록 보여줘", "나한테 맞는 거 다 보여줘") {WIDE}만 쓴다.
- 질문에 답하지 말고, 자료 이름만 쉼표로 구분해 출력한다."""


def parse_groups(text: str) -> list[SourceGroup]:
    """아는 이름만 남긴다"""
    names = [name.strip() for name in text.split(",")]
    return [SourceGroup(name) for name in dict.fromkeys(names) if name in list(SourceGroup)][:MAX_GROUPS]


def is_wide(text: str) -> bool:
    return WIDE in [name.strip() for name in text.split(",")]


def choice_result(text: str) -> ChoiceResult:
    if parse_groups(text) or is_wide(text):
        return ChoiceResult.CHOSEN
    # 분명히 "없음"일 때만 검색을 건너뛴다. 잘못 건너뛰면 있는 혜택도 없다고 답하게 된다
    return ChoiceResult.NONE if text.strip(" .\n") == ChoiceResult.NONE else ChoiceResult.UNREADABLE


def choose_sources(query: str) -> SourceChoice:
    reply = chat(SYSTEM, [Message(role=Role.USER, content=f"[질문]\n{query}")])
    return SourceChoice(
        groups=parse_groups(reply.text), result=choice_result(reply.text), wide=is_wide(reply.text),
        input_tokens=reply.input_tokens, output_tokens=reply.output_tokens,
    )
