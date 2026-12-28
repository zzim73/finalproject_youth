"""서류 찾기의 기록장(State)과 횟수 제한"""
import operator
from typing import Annotated, TypedDict

MAX_OPEN, MAX_SEARCH, MIN_OPEN = 8, 6, 3
MAX_TURN = MAX_OPEN + MAX_SEARCH + 2   # 찾기 AI가 결정하는 횟수
MAX_RETRY = 1                          # 검사에서 찾기로 돌려보내는 횟수


class DocState(TypedDict, total=False):
    no: str               # 정책 번호 (처음에 넣는 값)
    policy: dict | None   # 정책 정보. 없는 번호면 None
    messages: Annotated[list, operator.add]   # 찾기 AI와 도구가 주고받은 말
    log: Annotated[list, operator.add]        # 무엇을 열고 검색했는지

    pages: dict     # 연 주소 → open_page 결과
    seen: set       # 열어도 되는 주소 (AI가 지어낸 주소는 못 연다)
    files: dict     # 파일 주소 → (이름, 그 파일이 있던 페이지)
    sources: dict   # 주소 → 글 (인용이 진짜인지 확인용)

    turns: int
    opens: int
    searches: int
    tries: int      # 검사한 횟수 (몇 곳 안 보고 포기한 것은 빼고)

    status: str     # 찾음 / 서류필요없음 / 신청하는정책아님 / 못찾음 / 모집전
    docs: list
    period: dict | None   # 공고에서 읽은 신청 기간 (Period). 못 찾았으면 None
    note: str
    problems: list  # 검사에서 나온 문제
    verdicts: dict  # (서류, 파일 주소) → 양식 검사 결과. 두 번 검사하지 않는다
    card: dict      # 다음 담당에게 넘길 인계 카드


def is_last(state: DocState) -> bool:
    """횟수를 다 써서 더 찾을 수 없는가"""
    return state["turns"] >= MAX_TURN or (state["opens"] >= MAX_OPEN and state["searches"] >= MAX_SEARCH)
