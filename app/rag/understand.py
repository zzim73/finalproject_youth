"""질의 이해: 질문과 앞 대화로 검색할 글을 만든다"""
import re

from .llm import chat
from .schemas import Message, Role, SearchQuery

SYSTEM = """너는 검색어를 만드는 도구야. 앞 대화와 마지막 질문을 보고, 앞 대화 없이도 뜻이 통하는 검색용 질문 한 문장으로 다시 써.
- "그거", "이거", "둘 다"처럼 가리키는 말은 앞 대화에 나온 이름으로 바꾼다.
- 앞 대화와 질문에 없는 이름, 금액, 조건을 새로 만들지 않는다.
- 빼 달라는 지역이 있으면 "강남구 말고"처럼 지역 이름 바로 뒤에 "말고"를 붙여 쓴다.
- 마지막 말이 인사, 감사, 맞장구처럼 묻는 것이 없는 말이면 앞 대화를 붙이지 않고 그대로 쓴다.
- 마지막 질문이 앞 대화와 다른 이야기면 앞 대화는 버리고 질문을 그대로 쓴다.
- "더 보기"처럼 더 보여 달라는 말이면 앞에서 찾던 것과 조건만 다시 쓴다. 앞 답에 나온 공고 이름을 넣거나 "그 밖에", "제외하고" 같은 말을 붙이지 않는다.
- 질문에 답하지 말고, 다시 쓴 문장만 출력한다."""


# "이 공고들", "둘 다", "이 중에"처럼 앞 답의 여러 공고를 가리키는 말. "아이 둘"이나 "많이 중요한"은 걸리지 않게 한다
POINTS_BACK = re.compile(
    r"(?:^|\s)(?:이|그|위|앞|저|방금|아까)\S*\s(?:\S+\s)?(?:공고|정책|과정|훈련|행사|전시|공연|사업|혜택|대출|지원|주택|제도|것)들"
    r"|(?:^|\s)(?:이것|그것|얘네)들|(?:^|\s)둘\s?(?:다|중|사이)|(?:^|\s)두\s?(?:개|공고|정책|과정|사업|혜택|제도|대출)"
    r"|(?:^|\s)(?:이|그|저)\s?중(?=에|엔|\s|$)")
ASKS_OTHERS = re.compile(r"말고|(?:이|그) ?외|제외하|다른\s?(?:공고|정책|과정|행사|사업|혜택|거|것|곳|데)")


def refers_back(question: str, history: list[Message]) -> bool:
    """앞 답에서 말한 공고들만 놓고 물었는가. 그렇다면 새로 찾은 공고를 섞으면 안 된다"""
    return bool(history) and bool(POINTS_BACK.search(question)) and not ASKS_OTHERS.search(question)


def understand(question: str, history: list[Message]) -> SearchQuery:
    if not history:
        # 가리킬 앞 대화가 없으면 다시 쓸 것도 없다. 호출을 아끼고 검색 결과도 매번 같게 한다
        return SearchQuery(text=question)
    talk = "\n".join(f"{m.role}: {m.content}" for m in history)
    # 대화를 글 하나로 묶어 보낸다: 대화 그대로 보내면 LLM이 다시 쓰지 않고 질문에 답해 버리기 쉽다
    reply = chat(SYSTEM, [Message(role=Role.USER, content=f"[앞 대화]\n{talk}\n\n[마지막 질문]\n{question}")])
    return SearchQuery(text=reply.text, input_tokens=reply.input_tokens, output_tokens=reply.output_tokens)
