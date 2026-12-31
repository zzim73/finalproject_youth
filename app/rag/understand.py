"""질의 이해: 질문과 앞 대화에서 의도, 지역, 나이, 찾을 자료, 검색할 글, 바뀐 프로필을 JSON으로 뽑는다"""
import re

from pydantic import ValidationError

from .llm import LlmError, chat
from .schemas import (
    Found, Intent, JobStatus, MaritalStatus, Message, MilitaryStatus, Profile, ProfileChange, ProfileField, Role, SchoolStatus, Sido, SourceGroup, Understanding,
)

MAX_GROUPS = 3   # 출처마다 보장하는 자리를 합쳐도 넘겨줄 문서 수(TOP_K)를 넘지 않는 수

SYSTEM = f"""너는 청년 혜택을 찾는 사람의 말을 검색 조건으로 바꾸는 도구야. 앞 대화와 마지막 질문을 보고 JSON의 칸을 채운다. 질문에 답하지 않는다. 앞 대화는 마지막 질문을 이해하는 데만 쓴다.

[query: 검색할 글]
- 앞 대화 없이도 뜻이 통하는 질문 한 문장으로 다시 쓴다. "그거", "이거", "둘 다"처럼 가리키는 말은 앞 대화에 나온 이름으로 바꾼다.
- 앞 대화와 질문에 없는 이름, 금액, 조건을 새로 만들지 않는다. 빼 달라는 지역은 여기에 쓰지 않고 regions_out에만 쓴다.
- 마지막 질문이 앞 대화와 다른 이야기거나 인사, 감사, 맞장구면 앞 대화는 버리고 그대로 쓴다.
- "더 보기"처럼 더 보여 달라는 말이면 앞에서 찾던 것과 조건만 다시 쓴다. 앞 답에 나온 공고 이름을 넣거나 "그 밖에", "제외하고" 같은 말을 붙이지 않는다.

[groups: 찾을 자료]
- {SourceGroup.POLICY}: 정부·지자체의 청년 지원 제도. 일자리, 주거, 교육, 금융, 복지, 문화 분야의 지원금, 대출, 서비스, 프로그램
- {SourceGroup.RECRUIT}: 기관의 직원·인턴 채용공고
- {SourceGroup.TRAINING}: 학원 등 훈련기관의 직업훈련 과정
- {SourceGroup.CULTURE}: 공연, 전시, 축제, 체험 같은 개별 문화행사
- {SourceGroup.HOUSING}: 공공임대·공공분양 주택의 모집 공고
고르는 법:
- 답이 있을 만한 자료를 관련이 큰 순서로 고른다. 분명하면 하나만, 애매하면 {MAX_GROUPS}개까지 고른다.
- 같은 분야라도 지원 제도를 찾는지, 개별 공고·과정·행사를 찾는지 구분한다. 둘 다일 수 있으면 둘 다 고른다.
- 혜택을 직접 묻지 않아도 힘들거나 막막한 처지를 말하면 {SourceGroup.POLICY}을 고른다. 도울 제도가 있을 수 있다.
- 무엇을 배우거나 만들거나 해 보고 싶다고 말하면 {SourceGroup.TRAINING}을 빼지 않는다. 취미로 하는 것도 학원 과정이 있을 수 있다. 보거나 구경하고 싶다는 말은 여기에 들지 않는다.
- 자격증, 시험, 기술의 이름을 말하며 일정, 비용, 장소를 물으면 {SourceGroup.TRAINING}을 고른다. 혜택이라는 말이 없어도 그 과정을 찾는 것이다.
- 재미있는 일, 놀 거리, 쉬는 날 할 일, 갈 곳을 찾으면 {SourceGroup.CULTURE}를 고른다. 안부를 묻는 말투여도 재미있는 것이나 할 만한 것을 물었으면 여기에 든다.

[intent: 의도]
- {Intent.TALK}: 날씨나 주식처럼 어느 자료에도 답이 있을 수 없거나, 인사나 감사처럼 묻는 것이 없는 말. groups는 비운다. 제도나 공고에 쓰이는 말의 뜻, 나이나 소득 같은 기준, 신청하는 방법을 물었으면 혜택 이름이 없어도 {Intent.TALK}가 아니라 {Intent.FIND}이고 {SourceGroup.POLICY}을 고른다. 답이 있을지 애매하거나, 퇴사나 결혼처럼 자기 처지나 바뀐 사정을 말했거나, 가볍게 말했더라도 위의 고르는 법에 하나라도 들면 {Intent.TALK}가 아니라 {Intent.FIND}로 하고 가장 가까운 자료를 고른다.
- {Intent.LIST}: 직무, 분야, 주제, 이름, 목적을 하나도 말하지 않고 자료 전체에서 신청할 수 있는 것이나 목록을 보여 달라는 말. 예: "지원 가능한 채용공고 알려줘"는 {Intent.LIST}이고 groups는 {SourceGroup.RECRUIT}. 어느 자료인지도 말하지 않았으면("전체 공고 목록 보여줘", "나한테 맞는 거 다 보여줘") groups를 비운다. "청년"은 모든 자료에 해당하는 말이라 주제로 보지 않는다. "부산 청년 정책 뭐 있어"처럼 지역만 말한 것도 여기에 든다. 주거, 일자리, 교육, 금융, 복지, 문화 같은 분야를 말했으면 주제를 말한 것이라 {Intent.FIND}다. 학력, 나이, 경력만 말하고 일할 곳이나 갈 수 있는 회사를 물으면 직무는 말하지 않은 것이므로 {Intent.LIST}이고 {SourceGroup.RECRUIT}이다.
- {Intent.FIND}: 그 밖의 모든 질문. 무엇을 찾는지는 앞 대화까지 합쳐서 본다. "간호사 채용", "월세 지원", "청년 대출", "빵 만들기"처럼 무엇을 찾는지 말했으면 여기에 든다. "영구임대 다 보여줘"처럼 "다"나 "전부"를 붙여 말해도 마찬가지다. 신청하는 곳, 방법, 서류, 기간을 물었으면 어떤 혜택인지 말하지 않았어도 목록을 보여 달라는 말이 아니므로 여기에 든다.

[keywords: 공고의 말]
- 이 사람에게 필요한 공고의 제목이나 설명에 쓰일 만한 말을 다섯까지 쓴다. 공고는 일상말 대신 제도에서 쓰는 말로 적혀 있다. 예: "방세가 밀렸어요"는 월세 지원, 주거비, 긴급복지, 임대료 체납.
- 질문에 없는 지역, 나이, 금액은 쓰지 않는다. 질문에 이름이 나온 공고를 찾는 것이면 그 이름만 쓴다.

[regions, regions_out: 지역]
- regions는 찾는 곳, regions_out은 빼 달라는 곳이다. 말하지 않았으면 비운다. 앞 대화에서 말한 지역은 마지막 질문에도 이어질 때만 쓴다.
- 시·도는 {", ".join(Sido)} 가운데 하나로 쓰고, 구·시·군은 "강남구"처럼 끝까지 쓴다. "서울 강남구"는 서울과 강남구 두 개로 나눈다. 단, 빼 달라는 곳이면 강남구만 쓴다.
- 여러 곳을 묶은 말은 그대로 쓰지 않고 그 안의 시·도로 풀어 쓴다. 수도권은 서울, 인천, 경기이고, 충청은 대전, 세종, 충북, 충남이다. 영남, 호남도 광역시까지 넣는다. "지방"은 regions를 비우고 regions_out에 수도권의 시·도를 쓴다.
- 사는 곳과 찾는 곳을 다르게 말했으면 찾는 곳만 쓴다. "꼭 서울이 아니어도 돼"는 빼 달라는 말이 아니다.

[age, profile_changes: 이 사람에 대한 말]
- age는 이 사람이 스스로 말한 만 나이다. 가족이나 다른 사람의 나이, 공고의 나이 조건, 말하지 않은 나이는 null로 둔다.
- profile_changes에는 마지막 질문에서 사정이 바뀌었다고 말한 것만 쓴다(퇴사, 취업, 이사, 결혼, 졸업, 전역 등). 원래 그렇다는 말, 바뀔 예정이거나 바라는 것, 가족의 일은 쓰지 않는다. 짐작해서 채우지 않는다.
- value는 {ProfileField.JOB}이면 {", ".join(JobStatus)} 중 하나, {ProfileField.MARITAL}이면 {", ".join(MaritalStatus)} 중 하나, {ProfileField.SCHOOL}이면 {", ".join(SchoolStatus)} 중 하나, {ProfileField.MILITARY}이면 {", ".join(MilitaryStatus)} 중 하나, {ProfileField.WORKED}이면 true나 false, {ProfileField.INCOME}과 {ProfileField.CAREER}이면 숫자만 쓴다."""


# "이 공고들", "둘 다", "이 중에"처럼 앞 답의 여러 공고를 가리키는 말. "아이 둘"이나 "많이 중요한"은 걸리지 않게 한다
POINTS_BACK = re.compile(
    r"(?:^|\s)(?:이|그|위|앞|저|방금|아까)\S*\s(?:\S+\s)?(?:공고|정책|과정|훈련|행사|전시|공연|사업|혜택|대출|지원|주택|제도|것)들"
    r"|(?:^|\s)(?:이것|그것|얘네)들|(?:^|\s)둘\s?(?:다|중|사이)|(?:^|\s)두\s?(?:개|공고|정책|과정|사업|혜택|제도|대출)"
    r"|(?:^|\s)(?:이|그|저)\s?중(?=에|엔|\s|$)")
ASKS_OTHERS = re.compile(r"말고|(?:이|그) ?외|제외하|다른\s?(?:공고|정책|과정|행사|사업|혜택|거|것|곳|데)")


def refers_back(question: str, history: list[Message]) -> bool:
    """앞 답에서 말한 공고들만 놓고 물었는가. 그렇다면 새로 찾은 공고를 섞으면 안 된다"""
    return bool(history) and bool(POINTS_BACK.search(question)) and not ASKS_OTHERS.search(question)


def is_valid(change: ProfileChange) -> bool:
    """프로필에 넣을 수 없는 값("퇴사함")은 나중에 확인 버튼을 눌러도 저장되지 않으므로 미리 버린다"""
    try:
        Profile.model_validate({change.field: change.value})
    except ValidationError:
        return False
    return True


def understand(question: str, history: list[Message]) -> Found:
    talk = "\n".join(f"{m.role}: {m.content}" for m in history)
    # 대화를 글 하나로 묶어 보낸다: 대화 그대로 보내면 LLM이 앞 답의 말투를 따라 하기 쉽다
    given = f"[앞 대화]\n{talk}\n\n[마지막 질문]\n{question}" if history else f"[마지막 질문]\n{question}"
    reply = chat(SYSTEM, [Message(role=Role.USER, content=given)], Understanding)
    try:
        read = Understanding.model_validate_json(reply.text)
    except ValidationError as e:
        raise LlmError(f"질문을 이해한 결과를 읽지 못했어요: {e}") from e
    return Found(
        hits=[], input_tokens=reply.input_tokens, output_tokens=reply.output_tokens,
        understanding=read.model_copy(update={
            # 가리킬 앞 대화가 없으면 다시 쓸 것도 없다. 질문을 그대로 써야 검색 결과가 덜 흔들린다
            "query": read.query if history else question,
            "groups": list(dict.fromkeys(read.groups))[:MAX_GROUPS],
            "profile_changes": [c for c in read.profile_changes if is_valid(c)],
        }),
    )
