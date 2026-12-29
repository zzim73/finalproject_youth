"""LLM과 모델 없이 도는 자가 점검: .venv/bin/python -m app.rag.check"""
import warnings
from datetime import date
from unittest.mock import patch

import numpy as np

from . import search
from . import answer as answer_module
from .answer import GUEST, PERSONAL_MARK, age_on, answer, cited_hits, describe_hit, describe_profile, needs_review, won
from .route import choice_result, parse_groups
from .schemas import (
    ChoiceResult, ConditionCheck, ConditionResult, DocMeta, Document, Eligibility, JobStatus, LlmReply, Message, Profile, RagInput, Round, SearchHit, Source, SourceGroup, Verdict,
)
from .search import Bm25, fill_seats, grams, is_past_policy, load_vectors, merge, top


class FakeDb:
    """chunk 표 대신: 공고마다 한 줄"""
    def __init__(self) -> None:
        self.rows: dict[str, tuple[str, np.ndarray]] = {}

    def read(self, _: str) -> tuple[set[tuple[str, str]], dict[str, np.ndarray]]:
        return {(i, key) for i, (key, _) in self.rows.items()}, dict(self.rows.values())

    def save(self, _: str, rows: list[tuple[str, str, str, str, np.ndarray]]) -> None:
        self.rows.update({i: (key, vector) for i, _, _, key, vector in rows})


class FakeModel:
    """글자 수를 벡터로 주고, 무엇을 새로 만들었는지 적어 둔다"""
    def __init__(self) -> None:
        self.made: list[str] = []

    def encode(self, texts: list[str], **_: object) -> np.ndarray:
        self.made += texts
        return np.array([[float(len(t))] for t in texts])


def main() -> None:
    assert grams("청년 수당") == ["청년", "년수", "수당"]
    assert grams("a") == []
    assert grams("lh 전세") == grams("LH 전세")
    assert np.flatnonzero(Bm25(["청년 수당 안내", "행복주택 공고", "수당"]).scores("행복 주택")).tolist() == [1]
    assert top(np.array([1.0, 3.0, 2.0]), np.array([True, False, True])) == [2, 0]
    assert merge([[5, 7], [7, 9]]) == [7, 5, 9]   # 두 순위에 모두 있는 문서가 먼저

    def doc(text: str, *items: str) -> Document:
        return Document(doc_id=items[0], source=Source.TRAINING, item_ids=list(items), text=text, meta=DocMeta())

    db, model = FakeDb(), FakeModel()
    with patch.object(search, "read_vectors", db.read), patch.object(search, "save_vectors", db.save):
        assert load_vectors([doc("가", "a"), doc("나나", "b"), doc("가", "c")], model, "").tolist() == [[1], [2], [1]]
        # 순서가 바뀌고 한 건이 새로 들어와도 새 글만 만들고, 벡터는 제 글을 따라간다
        assert load_vectors([doc("다다다", "d"), doc("나나", "b", "b2"), doc("가", "a")], model, "").tolist() == [[3], [2], [1]]
        assert model.made == ["가", "나나", "다다다"]
        assert sorted(db.rows) == ["a", "b", "b2", "c", "d"]   # 같은 글에 회차만 늘어도 그 공고의 줄이 생긴다

    crowd = list(range(20))
    assert fill_seats(crowd, [], set()) == crowd[:10]
    assert fill_seats(crowd, [crowd], set()) == crowd[:10]
    # 전체 순위에 없는 출처도 3자리는 받고, 전체 10자리는 넘지 않는다
    assert fill_seats(crowd, [crowd, [90, 91, 92, 93]], set()) == [0, 1, 2, 3, 4, 5, 6, 90, 91, 92]
    # 지난 정책은 가장 높은 하나만 남고, 빈자리와 보장 자리는 다음 순위가 채운다
    assert fill_seats(crowd, [crowd], {1, 2, 5}) == [0, 1, 3, 4, 6, 7, 8, 9, 10, 11]
    assert fill_seats(crowd, [crowd, [90, 91, 92, 93]], {0, 1, 2, 90}) == [0, 3, 4, 5, 6, 7, 8, 91, 92, 93]

    # 보장 자리가 10개를 넘거나 같은 문서가 두 출처에 있어도 10개까지, 한 번씩만
    many = fill_seats(crowd, [[n, n + 1, n + 2] for n in (0, 30, 60, 90)], set())
    assert len(many) == len(set(many)) == 10
    assert fill_seats(crowd, [crowd, crowd], set()) == crowd[:10]

    def past(source: Source, number: str, end: date | None) -> bool:
        doc = Document(doc_id="", source=source, item_ids=[f"{source}:{number}"], text="", meta=DocMeta(apply_end=end))
        return is_past_policy(doc, date(2026, 12, 23))

    assert past(Source.POLICY, "20250315005400210612", date(2025, 4, 1))
    assert not past(Source.POLICY, "20260315005400210612", date(2026, 4, 1))   # 올해 등록
    assert not past(Source.POLICY, "20250315005400210612", date(2026, 12, 23))   # 오늘까지 신청
    assert not past(Source.POLICY, "20250315005400210612", None)
    assert not past(Source.RECRUIT, "307819", date(2025, 4, 1))

    with warnings.catch_warnings(record=True) as warned:
        warnings.simplefilter("always")
        assert not past(Source.POLICY, "R-2025-001", date(2025, 4, 1)) and len(warned) == 1

    assert parse_groups("정책, 채용,정책") == [SourceGroup.POLICY, SourceGroup.RECRUIT]
    assert parse_groups("없음") == []
    assert len(parse_groups("정책,채용,훈련,주택")) == 3

    assert choice_result("정책, 채용") is ChoiceResult.CHOSEN
    assert choice_result("없음.") is ChoiceResult.NONE
    assert choice_result("") is choice_result("관련 자료를 고를 수 없음") is ChoiceResult.UNREADABLE

    assert [won(n) for n in (0, 35_000_000, 123_456_789, 100_000_000)] == ["0원", "3,500만원", "1억 2,345만 6,789원", "1억원"]
    birthday = date(2000, 12, 23)
    assert age_on(birthday, date(2026, 12, 22)) == 25
    assert age_on(birthday, date(2026, 12, 23)) == 26
    text = describe_profile(Profile(birthDate=birthday, hasWorkHistory=False, annualIncome=35_000_000), date(2026, 12, 23))
    assert "2000" not in text and "만 나이: 26" in text and "일한 경험: 없음" in text and "학력: 모름" in text and "연소득: 3,500만원" in text

    hits = [
        SearchHit(doc_id=f"d{n}", item_ids=[f"i{n}"], title="", url=None, text="본문",
                  rounds=[Round(item_id=f"i{n}", start=date(2027, 1, 5), end=None)])
        for n in range(1, 4)
    ]
    assert [h.doc_id for h in cited_hits("가[3] 나[1, 3] 다[9] 라[0]", hits)] == ["d3", "d1"]
    shown = describe_hit(1, hits[0], [Verdict(item_id="i1", status=Eligibility.UNMET), Verdict(item_id="i2", status=Eligibility.MET)])
    assert "2027-01-05" in shown and "미충족" in shown and "i2" not in shown

    def verdict(result: ConditionResult, evidence: str | None = None) -> Verdict:
        check = ConditionCheck(condition="추가 자격", result=result, reason="이유", evidence=evidence)
        return Verdict(item_id="i1", status=Eligibility.NEEDS_CHECK, checks=[check])

    linked = hits[0].model_copy(update={"url": "https://example.com", "text": "무주택 세대주"})
    shown = describe_hit(1, linked, [verdict(ConditionResult.NEEDS_CHECK, "무주택: 세대주")])
    assert "추가 자격: 확인 필요 - 이유" in shown and "원문:" not in shown and "링크: https" in shown   # 이미 있는 글은 또 넣지 않는다
    assert "원문: 공고문 참조" in describe_hit(1, linked, [verdict(ConditionResult.NEEDS_CHECK, "공고문 참조")])
    assert "추가 자격" not in describe_hit(1, linked, [verdict(ConditionResult.NO_LIMIT)])
    # Spring이 보내는 이름(itemId·result)으로도 읽히고, 회차마다 똑같은 판정은 한 번만 들어간다
    from_spring = [Verdict.model_validate({"itemId": i, "result": "확인 필요", "checks": [
        {"condition": "추가 자격", "result": "확인 필요", "required": None, "mine": None, "reason": "이유", "evidence": None}]}) for i in ("i1", "i2")]
    assert describe_hit(1, linked.model_copy(update={"item_ids": ["i1", "i2"]}), from_spring).count("자격 판정") == 1
    assert needs_review([verdict(ConditionResult.NEEDS_CHECK)]) and not needs_review([verdict(ConditionResult.MET)])

    # 프로필이 비었을 때만 가볍게 묻는 지시를 붙이고, 표시는 답에서 떼어 낸다
    systems: list[str] = []

    def fake_chat(system: str, _: list[Message]) -> LlmReply:
        systems.append(system)
        return LlmReply(text=f"끝났어요.[1]\n{PERSONAL_MARK}", input_tokens=0, output_tokens=0)

    with patch.object(answer_module, "chat", fake_chat):
        guest, member = (answer(RagInput(question="나 돼?", today=date(2026, 12, 23), profile=p), hits, [])
                         for p in (Profile(), Profile(jobStatus=JobStatus.EMPLOYED)))
    assert guest.text == "끝났어요.[1]" and guest.personal and GUEST in systems[0] and GUEST not in systems[1]
    print("통과")


if __name__ == "__main__":
    main()
