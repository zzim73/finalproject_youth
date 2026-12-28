"""서류 찾기 그래프
준비 → 찾기(AI) ⇄ 도구
        ↑ ↓
       검사(코드 + AI) → 정리
혼자 돌려 보기: .venv/bin/python -m app.docs.graph <정책번호>
"""
import json
import sys
from collections.abc import Generator

from langgraph.graph import END, START, StateGraph

from .nodes import card, check, find, prepare, use_tools
from .state import MAX_RETRY, DocState, is_last


def after_prepare(state: DocState) -> str:
    return "find" if state["policy"] else END


def after_find(state: DocState) -> str:
    """결론(Finish)만 냈으면 검사로, 도구를 골랐으면 도구로"""
    return "check" if all(c["name"] == "Finish" for c in state["messages"][-1].tool_calls) else "use_tools"


def after_check(state: DocState) -> str:
    """문제가 있으면 한 번만 다시 찾는다 (몇 곳 안 보고 포기했으면 더 찾게 한다). 그래도 남은 문제는 카드에 적어 넘긴다"""
    return "find" if state["problems"] and state["tries"] <= MAX_RETRY and not is_last(state) else "card"


def assemble(checkpointer=None):
    builder = StateGraph(DocState)
    for name, fn in [("prepare", prepare), ("find", find), ("use_tools", use_tools), ("check", check), ("card", card)]:
        builder.add_node(name, fn)
    builder.add_edge(START, "prepare")
    builder.add_conditional_edges("prepare", after_prepare, ["find", END])
    builder.add_conditional_edges("find", after_find, ["use_tools", "check"])
    builder.add_edge("use_tools", "find")
    builder.add_conditional_edges("check", after_check, ["find", "card"])
    builder.add_edge("card", END)
    return builder.compile(checkpointer=checkpointer)


graph = assemble()


def find_docs(no: str) -> Generator[tuple[str, dict], None, dict | None]:
    """찾는 동안 지금 하는 일을 하나씩 내보내고(nodes.tell), 다 찾으면 인계 카드를 돌려준다. 없는 번호면 None"""
    found = None
    for mode, data in graph.stream({"no": no}, {"recursion_limit": 50}, stream_mode=["custom", "updates"]):
        if mode == "custom":
            yield data
        elif "card" in data:
            found = data["card"]["card"]
    return found


if __name__ == "__main__":
    def run():
        print(json.dumps((yield from find_docs(sys.argv[1])), ensure_ascii=False, indent=1))
    for name, data in run():
        print(name, data)
