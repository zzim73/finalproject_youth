"""바꾸면 답이 달라질 수 있는 조건. 화면이 '다른 조건으로 확인하기'에서 이것만 바꾸게 한다"""
import re

from .schemas import Condition, ConditionResult, SearchHit, Verdict

# 왼쪽은 Spring(ConditionType)이 붙인 이름. '특화 분야'는 여러 개를 고르는 칸이라 아직 바꿀 수 없다
CHECKED = {
    "나이": Condition.BIRTH, "지역": Condition.REGION, "학력": Condition.SCHOOL, "전공": Condition.MAJOR,
    "취업 상태": Condition.JOB, "결혼": Condition.MARITAL, "소득": Condition.INCOME,
}
IN_TEXT = {
    Condition.MEDIAN_INCOME: re.compile(r"중위\s*소득|가구\s*소득|가구당 월평균"),
    Condition.HOMELESS: re.compile(r"무주택"),
    Condition.CHILDREN: re.compile(r"자녀|출산|임신|신생아"),
}


def unmet_conditions(verdicts: list[Verdict]) -> set[Condition]:
    return {CHECKED[c.condition] for v in verdicts for c in v.checks if c.result is ConditionResult.UNMET and c.condition in CHECKED}


def used_conditions(cited: list[SearchHit], verdicts: list[Verdict], blocked: set[Condition]) -> list[Condition]:
    """바꾸면 결과가 달라질 수 있는 조건만. 이미 맞는 조건까지 내놓으면 필요 없는 답에도 버튼이 나온다"""
    ids = {i for h in cited for i in h.item_ids}
    mine = [v for v in verdicts if v.item_id in ids]
    used = blocked | unmet_conditions(mine)
    # 프로필이 비어 정하지 못한 조건
    used |= {CHECKED[c.condition] for v in mine for c in v.checks
             if c.result is ConditionResult.NEEDS_CHECK and c.required and c.mine is None and c.condition in CHECKED}
    # 프로필에 칸이 없어 늘 모르는 조건
    used |= {condition for condition, words in IN_TEXT.items() if any(words.search(h.text) for h in cited)}
    return [c for c in Condition if c in used]   # 화면에 늘 같은 순서로 나오게
