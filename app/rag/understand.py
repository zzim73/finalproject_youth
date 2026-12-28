"""질의 이해: 질문과 앞 대화로 검색할 글을 만든다"""
from .llm import chat
from .schemas import Message, Role, SearchQuery

SYSTEM = """너는 검색어를 만드는 도구야. 앞 대화와 마지막 질문을 보고, 앞 대화 없이도 뜻이 통하는 검색용 질문 한 문장으로 다시 써.
- "그거", "이거", "둘 다"처럼 가리키는 말은 앞 대화에 나온 이름으로 바꾼다.
- 앞 대화와 질문에 없는 이름, 금액, 조건을 새로 만들지 않는다.
- 마지막 질문이 앞 대화와 다른 이야기면 앞 대화는 버리고 질문을 그대로 쓴다.
- 질문에 답하지 말고, 다시 쓴 문장만 출력한다."""


def understand(question: str, history: list[Message]) -> SearchQuery:
    if not history:
        # 가리킬 앞 대화가 없으면 다시 쓸 것도 없다. 호출을 아끼고 검색 결과도 매번 같게 한다
        return SearchQuery(text=question)
    talk = "\n".join(f"{m.role}: {m.content}" for m in history)
    # 대화를 글 하나로 묶어 보낸다: 대화 그대로 보내면 LLM이 다시 쓰지 않고 질문에 답해 버리기 쉽다
    reply = chat(SYSTEM, [Message(role=Role.USER, content=f"[앞 대화]\n{talk}\n\n[마지막 질문]\n{question}")])
    return SearchQuery(text=reply.text, input_tokens=reply.input_tokens, output_tokens=reply.output_tokens)
