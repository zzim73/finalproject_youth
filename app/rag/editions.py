"""해마다 다시 올라오는 정책의 짝 찾기: 지난 공고 대신 가장 새 공고로 답하게 한다"""
import re
from collections import defaultdict
from datetime import date

from .schemas import Document, PolicyMeta, Source

ASKABLE_YEARS = 3   # "2001년생"처럼 공고와 무관한 해를 지난 공고를 묻는 말로 읽지 않게 최근 몇 해만 본다
CENTURY = 2000
YEAR_IN_NAME = re.compile(r"(?:202\d|(?<!\d)2\d(?=\s*년))\s*(?:학?년도?)?")
NOT_LETTER = re.compile(r"[^0-9a-z가-힣]")
GOVERNMENT = re.compile(r"\S+(?:시|도|군|구|부|처|청|위원회)(?=\s|$)")
PAST_WORDS = re.compile(r"작년|지난\s?해|전년|재작년|지난\s?공고|이전\s?공고")
ASKED_YEAR = re.compile(r"(?<!\d)(?:20)?(\d\d)\s*년(?!생)|(?<!\d)20(\d\d)(?!\d)")


def asks_past(question: str, today: date) -> bool:
    """작년과 비교하거나 지난 해를 콕 집어 물었는가"""
    years = [CENTURY + int(a or b) for a, b in ASKED_YEAR.findall(question)]
    return bool(PAST_WORDS.search(question)) or any(today.year - ASKABLE_YEARS <= y < today.year for y in years)


def policy_key(policy: PolicyMeta) -> tuple[str, frozenset[str]]:
    # 지역까지 같아야 한다: "청년 일자리사업"처럼 이름만 같은 다른 구의 정책이 있다
    return NOT_LETTER.sub("", YEAR_IN_NAME.sub("", policy.name.lower())), frozenset(policy.regions)


def same_government(a: PolicyMeta, b: PolicyMeta) -> bool:
    """둘 다 기관을 밝혔는데 겹치는 곳이 없으면 다른 정책이다. '주택정책관'처럼 부서만 적힌 공고가 많아 그때는 이름과 지역을 믿는다"""
    mine, other = set(GOVERNMENT.findall(a.agency)), set(GOVERNMENT.findall(b.agency))
    return not mine or not other or bool(mine & other)


def edition_year(doc: Document) -> int:
    """몇 년 공고인가. 종료일이 없으면 등록한 해로 본다"""
    end = doc.meta.apply_end
    return end.year if end else doc.meta.policy.registered_year or date.min.year


def group_editions(docs: list[Document]) -> dict[int, list[int]]:
    """정책마다 같은 정책의 다른 공고들"""
    groups: dict[tuple[str, frozenset[str]], list[int]] = defaultdict(list)
    for i, doc in enumerate(docs):
        if doc.source is Source.POLICY and doc.meta.policy:
            groups[policy_key(doc.meta.policy)].append(i)
    return {i: others for group in groups.values() for i in group
            if (others := [j for j in group if j != i and same_government(docs[i].meta.policy, docs[j].meta.policy)])}


def newer_edition(i: int, docs: list[Document], editions: dict[int, list[int]], today: date) -> int | None:
    """작년이나 그 전 공고면 가장 새 공고. 없으면 None. 마감일 없이 "신청 마감"으로만 적힌 공고는 등록한 해로 본다"""
    if i not in editions:   # 짝이 없거나 정책이 아닌 문서
        return None
    year, end = edition_year(docs[i]), docs[i].meta.apply_end
    if not date.min.year < year < today.year:
        return None
    newer = [j for j in editions.get(i, []) if edition_year(docs[j]) > year or (end and (docs[j].meta.apply_end or date.min) > end)]
    return max(newer, key=lambda j: (edition_year(docs[j]), docs[j].meta.apply_end or date.min, docs[j].doc_id), default=None)
