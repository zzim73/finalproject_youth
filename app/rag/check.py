"""LLM과 모델 없이 도는 자가 점검: .venv/bin/python -m app.rag.check"""
from datetime import date
from unittest.mock import patch

import numpy as np

from . import search
from . import answer as answer_module
from . import find as find_module
from . import understand as understand_module
from .answer import GUEST, UNVERIFIED, MORE_QUESTION, PERSONAL_MARK, age_on, answer, cited_hits, same_region_left, same_topic_left, new_picks_left, soften_count, describe_hit, describe_profile, has_more, needs_review, next_question, only_bundled, won
from .editions import asks_past, group_editions, newer_edition
from .conditions import used_conditions
from .schemas import (
    Answer, Condition, ConditionCheck, ConditionResult, DocMeta, Document, Eligibility, Found, Household, Intent, JobStatus, LlmReply, Message, NextAction, NextStep, PolicyMeta, Profile,
    ProfileChange, RagInput, Round, SearchHit, Sido, Source, SourceGroup, Understanding, Verdict,
)
from .shortlist import distance, shortlist
from .understand import refers_back
from .verify import Basis, Problem, verify
from .search import FORMS, TOP_K, TOP_K_SHORT, Bm25, course_name, fill_seats, grams, is_common, is_named, is_over, is_told, is_for, match_places, only_in, is_past_policy, load_vectors, merge, notice_url, open_rounds, top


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
    assert fill_seats(crowd, [], set(), 10) == crowd[:10]
    assert fill_seats(crowd, [crowd], set(), 10) == crowd[:10]
    assert fill_seats(crowd, [crowd], set(), 15) == crowd[:15]
    # 전체 순위에 없는 출처도 3자리는 받고, 전체 10자리는 넘지 않는다
    assert fill_seats(crowd, [crowd, [90, 91, 92, 93]], set(), 10) == [0, 1, 2, 3, 4, 5, 90, 91, 92, 93]
    # 지난 정책은 가장 높은 하나만 남고, 빈자리와 보장 자리는 다음 순위가 채운다
    assert fill_seats(crowd, [crowd], {1, 2, 5}, 10) == [0, 1, 3, 4, 6, 7, 8, 9, 10, 11]
    assert fill_seats(crowd, [crowd, [90, 91, 92, 93]], {0, 1, 2, 90}, 10) == [0, 3, 4, 5, 6, 7, 8, 91, 92, 93]

    # 보장 자리가 10개를 넘거나 같은 문서가 두 출처에 있어도 10개까지, 한 번씩만
    many = fill_seats(crowd, [[n, n + 1, n + 2] for n in (0, 30, 60, 90)], set(), 10)
    assert len(many) == len(set(many)) == 10
    assert fill_seats(crowd, [crowd, crowd], set(), 10) == crowd[:10]

    def past(source: Source, end: date | None) -> bool:
        doc = Document(doc_id="", source=source, item_ids=["i"], text="", meta=DocMeta(apply_end=end))
        return is_past_policy(doc, date(2026, 12, 23))

    assert not past(Source.POLICY, date(2025, 12, 31))   # 작년에 끝났어도 1년이 안 됐으면 남긴다
    assert past(Source.POLICY, date(2025, 12, 22))
    assert not past(Source.POLICY, date(2026, 1, 1))
    assert not past(Source.POLICY, None)
    assert not past(Source.RECRUIT, date(2025, 4, 1))

    def over(source: Source, end: date | None, text: str = "") -> bool:
        return is_over(Document(doc_id="", source=source, item_ids=["i"], text=text, meta=DocMeta(apply_end=end)), date(2026, 12, 30))

    assert over(Source.RECRUIT, date(2026, 12, 29)) and not over(Source.RECRUIT, date(2026, 12, 30)) and not over(Source.HOUSING_RENT, None)
    assert over(Source.CULTURE, None, "행사 기간: 2026년 9월 1일 ~ 2026년 9월 19일") and not over(Source.CULTURE, None, "행사 기간: 2026년 9월 1일 ~ 2027년 1월 3일")
    assert not over(Source.POLICY, date(2026, 3, 1))   # 끝난 정책은 다음 모집의 단서라 남긴다

    def policy(name: str, region: str, agency: str, end: date | None, registered: int) -> Document:
        meta = DocMeta(apply_end=end, policy=PolicyMeta(name=name, regions=[region], agency=agency, registered_year=registered))
        return Document(doc_id=name, source=Source.POLICY, item_ids=["i"], text="", meta=meta)

    yearly = [
        policy("2026 청년수당 지원", "서울", "청년사업담당관", date(2026, 3, 31), 2026),
        policy("2027년 청년수당 지원", "서울", "서울특별시 청년사업담당관", date(2027, 3, 31), 2027),
        policy("청년수당 지원", "서울 은평구", "은평구", date(2026, 3, 31), 2026),   # 이름은 같지만 다른 지역
        policy("청년 면접비", "전국", "대구광역시", date(2026, 3, 31), 2026),
        policy("청년 면접비", "전국", "부산광역시", date(2027, 3, 31), 2027),   # 이름과 지역 칸은 같지만 다른 기관
        policy("청년적금", "전국", "금융위원회", date(2026, 7, 3), 2026),
        policy("청년적금", "전국", "금융위원회", date(2026, 10, 16), 2026),
        policy("청년 인턴", "전국", "외교부", date(2026, 5, 30), 2026),
        policy("청년 인턴", "전국", "외교부 중남미국", None, 2027),   # 종료일이 없으면 등록한 해로 본다
    ]
    editions = group_editions(yearly)
    assert [newer_edition(i, yearly, editions, date(2027, 1, 4)) for i in range(9)] == [1, None, None, None, None, 6, None, 8, None]
    assert newer_edition(0, yearly, editions, date(2026, 12, 30)) is None   # 올해 끝난 공고는 해가 바뀔 때까지 그대로 쓴다
    new_year = date(2027, 1, 4)
    assert all(asks_past(q, new_year) for q in ("작년 거랑 뭐가 달라?", "2026년 청년수당 얼마였어?", "26년 공고 보여줘"))
    assert not any(asks_past(q, new_year) for q in ("2027년 청년수당 얼마야?", "2001년생인데 돼?", "02년생이야", "청년수당 언제 신청해?"))

    assert FORMS.search("신청 방법: 온라인\n제출 서류: 1. 신청서\n2. 등본") and FORMS.search("제출 서류: 필수\n주민등록초본")
    assert not FORMS.search("제출 서류: 홈페이지 참고") and not FORMS.search("신청 방법: 신청서 작성") and not FORMS.search("제출 서류: 지원대학 4곳 대상(개인 신청 불가)")

    def job(n: int, title: str, text: str) -> SearchHit:
        return SearchHit(doc_id=f"j{n}", source=Source.RECRUIT, item_ids=[f"j{n}"], title=title, url=None, text=text, rounds=[], open_total=9)

    jobs = [job(1, "전문의", "근무지역: 서울\n의사 면허"), job(2, "연구원", "학력: 석사, 박사"), job(3, "우편물 구분", "근무지역: 서울"),
            job(4, "상황관리원", "근무지역: 충북\n운전면허"), job(5, "경력직", "구분: 경력"), job(6, "장애인 전형 인턴", ""), job(7, "사무원", "학력: 고졸, 대졸(4년)\n근무지역: 서울")]
    student = Profile(schoolStatus="대학 재학", regionSido="서울", hasWorkHistory=False, specialConditions=[])
    wide_ask = RagInput(question="지원 가능한 채용공고 알려줘", profile=student, today=date(2026, 12, 30))
    picked = shortlist(wide_ask, jobs, [])
    assert [h.doc_id for h in picked.hits] == ["j3", "j7", "j4", "j1"] and "채용 9건" in picked.note and "3건은 이 사람과 맞지 않아 뺐다(학력 1건" in picked.note
    assert len(shortlist(wide_ask.model_copy(update={"profile": Profile()}), jobs, []).hits) == 7   # 모르는 사람이면 빼지 않는다
    told_before = wide_ask.model_copy(update={"history": [Message(role="assistant", content="우편물 구분이 있어요.")]})
    assert [h.doc_id for h in shortlist(told_before, jobs, []).hits] == ["j7", "j4", "j1"]
    plain_hits = [h.model_copy(update={"open_total": None}) for h in jobs]
    assert shortlist(wide_ask, plain_hits, []).hits == plain_hits   # 넓은 질문이 아니면 그대로 둔다

    region_check = ConditionCheck(condition="지역", result=ConditionResult.MET, required="서울 전체", mine="서울", reason="")
    no_age = ConditionCheck(condition="나이", result=ConditionResult.NO_LIMIT, reason="")
    judged = [Verdict(item_id="j3", status=Eligibility.MET, checks=[region_check, no_age]), Verdict(item_id="j9", status=Eligibility.MET, checks=[region_check])]
    home = jobs[2].model_copy(update={"source": Source.POLICY, "text": "추가 자격: 무주택, 기준 중위소득 150% 이하"})
    assert used_conditions([home], judged, set()) == [Condition.MEDIAN_INCOME, Condition.HOMELESS]   # 이미 맞는 지역은 내놓지 않는다
    failed = [Verdict(item_id="j3", status=Eligibility.UNMET, checks=[region_check.model_copy(update={"result": ConditionResult.UNMET})])]
    assert used_conditions([jobs[2]], failed, set()) == [Condition.REGION] and used_conditions([jobs[2]], judged, set()) == []
    assert picked.blocked == {Condition.SCHOOL, Condition.CAREER}
    assert [distance(j, Sido.INCHEON) for j in jobs[2:4]] == [1, 2] and distance(jobs[1], Sido.INCHEON) == 0
    assert notice_url(Source.RECRUIT, "recruit:307642", "http://www.pola.or.kr") == "https://job.alio.go.kr/recruitview.do?idx=307642"
    assert notice_url(Source.POLICY, "policy:2026", "https://youth.seoul.go.kr").endswith("ythPlcyDetail/2026")
    assert notice_url(Source.POLICY, "policy:2026", "https://a.kr/content.do?key=1") == "https://a.kr/content.do?key=1"
    assert "무주택: 예" in describe_profile(student, date(2026, 12, 30), Household(homeless=True)) and "무주택" not in describe_profile(student, date(2026, 12, 30))

    undated = [policy("청년 정장", "서울", "", None, 2025), policy("2026 청년 정장", "서울", "", date(2026, 12, 31), 2026)]
    assert newer_edition(0, undated, group_editions(undated), date(2026, 12, 30)) == 1   # 마감일이 없는 작년 공고도 새 공고로 바꾼다

    past_talk = [Message(role="user", content="정장"), Message(role="assistant", content="답")]
    assert all(refers_back(q, past_talk) for q in ("이 공고들의 신청 조건을 비교해 줘", "둘 다 신청할 수 있어?", "이 중에 무료인 건 뭐야?", "방금 말한 과정들 비교해줘"))
    assert not any(refers_back(q, past_talk) for q in ("아이 둘 있는데 받을 수 있어?", "많이 중요한 서류가 뭐야?", "이 공고들 말고 없어?", "더 보기"))
    assert not refers_back("이 공고들 비교해 줘", [])

    # 질의 이해부터 다음 행동까지: 다시 찾기와 되묻기는 코드가 한 번으로 막는다
    def run_find(question: str, step: NextStep | None, history: list[Message] = [], intent: Intent = Intent.FIND, regions: list[str] = ["강동구"]) -> tuple[Found, list[str]]:
        read = Understanding(intent=intent, query="다시 쓴 글", groups=[SourceGroup.TRAINING] * 2, keywords=["요리"], regions=regions, regions_out=["수원시"], age=None,
                             profile_changes=[ProfileChange(field="jobStatus", value="퇴사함"), ProfileChange(field="jobStatus", value="미취업자")])
        replies = [read, *([step] if step else [])]
        searched: list[str] = []

        def fake_llm(*_: object) -> LlmReply:
            return LlmReply(text=replies.pop(0).model_dump_json(), input_tokens=1, output_tokens=1)

        def fake_search(query: str, groups: list[SourceGroup], _: date, wide: bool, keywords: str, told: str, regions: list[str], out: list[str]) -> list[SearchHit]:
            searched.append(f"{query}|{len(groups)}|{wide}|{','.join(regions)}|{','.join(out)}")
            return [SearchHit(doc_id=f"{len(searched)}-{n}", source=Source.TRAINING, item_ids=["i"], title="", url=None, text="", rounds=[]) for n in range(20)]

        with patch.object(understand_module, "chat", fake_llm), patch.object(find_module, "chat", fake_llm), patch.object(find_module, "search", fake_search), patch.object(find_module, "mentioned", lambda *_: []):
            return find_module.find(RagInput(question=question, history=history, today=date(2026, 12, 31))), searched

    def step(action: NextAction, ask: str = "") -> NextStep:
        return NextStep(action=action, query="넓힌 글", groups=[], keywords=[], regions=["서울"], ask=ask)

    found, searched = run_find("요리 배울래", step(NextAction.ANSWER))
    assert searched == ["요리 배울래|1|False|강동구|수원시"] and found.input_tokens == 2   # 앞 대화가 없으면 질문 그대로, 같은 자료는 한 번만
    assert [c.value for c in found.understanding.profile_changes] == ["미취업자"]   # 프로필에 없는 값은 버린다
    found, searched = run_find("요리 배울래", step(NextAction.RETRY))
    assert searched[1:] == ["넓힌 글|1|False|서울|수원시"] and len(found.hits) == TOP_K_SHORT   # 한 번만 더 찾고, 빼 달라는 지역은 그대로다
    assert found.hits[0].doc_id == "2-0" and found.hits[-1].doc_id == "1-4" and [h.widened for h in found.hits] == [True] * TOP_K + [False] * 5
    assert run_find("신청 어디서 해?", step(NextAction.ASK, "어떤 혜택을 찾으세요?"))[0].ask
    assert run_find("신청 어디서 해?", step(NextAction.ASK, "나이가 어떻게 되세요?"))[0].ask is None   # 개인정보는 묻지 않는다
    asked_before = [Message(role="user", content="신청 어디서 해?"), Message(role="assistant", content="어떤 혜택을 찾으세요? 예를 들면 월세나 취업이 있어요.")]
    assert run_find("몰라", step(NextAction.ASK, "월세인가요, 취업인가요?"), asked_before)[0].ask is None   # 되묻기는 잇달아 하지 않는다
    assert run_find("안녕", None, intent=Intent.TALK)[1] == [] and "|False|" in run_find("강동구 과정 다 보여줘", step(NextAction.ANSWER), intent=Intent.LIST)[1][0]   # 곳을 말한 목록은 그곳부터 찾는다
    assert "|True|" in run_find("과정 다 보여줘", None, intent=Intent.LIST, regions=[])[1][0]
    assert len(run_find("더 보기", None, [Message(role="user", content="요리"), Message(role="assistant", content="제과 과정")])[1]) == 1

    assert [won(n) for n in (0, 35_000_000, 123_456_789, 100_000_000)] == ["0원", "3,500만원", "1억 2,345만 6,789원", "1억원"]
    birthday = date(2000, 12, 23)
    assert age_on(birthday, date(2026, 12, 22)) == 25
    assert age_on(birthday, date(2026, 12, 23)) == 26
    text = describe_profile(Profile(birthDate=birthday, hasWorkHistory=False, annualIncome=35_000_000), date(2026, 12, 23))
    assert "2000" not in text and "만 나이: 26" in text and "일한 경험: 없음" in text and "학력: 모름" in text and "연소득: 3,500만원" in text

    hits = [
        SearchHit(doc_id=f"d{n}", source=Source.POLICY, item_ids=[f"i{n}"], title="", url=None, text="본문",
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
    assert "추가 자격: 확인 필요 - 이유" in shown and "원문:" not in shown and "https" not in shown   # 이미 있는 글은 또 넣지 않는다
    assert "원문: 공고문 참조" in describe_hit(1, linked, [verdict(ConditionResult.NEEDS_CHECK, "공고문 참조")])
    assert "추가 자격" not in describe_hit(1, linked, [verdict(ConditionResult.NO_LIMIT)])
    # Spring이 보내는 이름(itemId·result)으로도 읽히고, 회차마다 똑같은 판정은 한 번만 들어간다
    from_spring = [Verdict.model_validate({"itemId": i, "result": "확인 필요", "checks": [
        {"condition": "추가 자격", "result": "확인 필요", "required": None, "mine": None, "reason": "이유", "evidence": None}]}) for i in ("i1", "i2")]
    assert describe_hit(1, linked.model_copy(update={"item_ids": ["i1", "i2"]}), from_spring).count("자격 판정") == 1
    assert needs_review([verdict(ConditionResult.NEEDS_CHECK)]) and not needs_review([verdict(ConditionResult.MET)])

    many = [h.model_copy(update={"title": f"과정{n}"}) for n, h in enumerate(hits, start=1)]
    assert only_bundled("빵", "세 개예요.[1][2][3]\n- 과정1: 가[1]\n- 과정2: 나", many, many) == [many[2]]   # 이름이나 제 번호가 있으면 남긴다
    assert not only_bundled("빵", "모두 상시예요.[1][2][3]", many, many) and len(only_bundled(MORE_QUESTION, "더 없어요.[1][2][3]", many, many)) == 3   # 묶음 번호뿐이면 가릴 근거가 없다

    five = [h.model_copy(update={"doc_id": f"m{n}", "source": Source.CULTURE if n == 6 else Source.TRAINING}) for n, h in enumerate([hits[0]] * 6, start=1)]
    assert has_more("빵 배울래", five[:4], [], five) and not has_more("빵 배울래", five[:5], [], five)   # 남은 것이 다른 종류면 더 보기가 없다
    assert has_more("빵 배울래", five[:1], five[1:2], five) and not has_more("빵 배울래", five[:3], [], five)   # 넷보다 적게 말했으면 다 말한 것이다
    assert not has_more(MORE_QUESTION, [], five[:1], five)

    shows = [five[5].model_copy(update={"doc_id": f"s{n}", "open": True, "title": f"무료전시 {n}", "text": f"행사명: 전시\n지역: 서울 {gu}"}) for n, gu in enumerate(["중구", "중구", "중구", "종로구"])]
    assert same_region_left("중구에서 하는 것만", shows[:2], shows) and not same_region_left("중구에서 하는 것만", shows[:3], shows)
    assert not same_region_left("서울 중구 전시", shows[:3], shows) and not same_region_left("중구 전시 언제까지야?", shows[:1], shows)
    assert not same_region_left("전시 보고 싶어", shows[:2], shows)
    assert same_topic_left("무료전시 있어?", shows[:3], shows) and not same_topic_left("무료전시 있어?", shows, shows) and not same_topic_left("무료전시 언제까지야?", shows[:1], shows)
    # 새로 추천한 것이 셋이거나 둘을 하나씩 소개했으면 남은 것을 알리고, 앞에서 말한 공고를 다시 물었거나 근거로 둘만 들었으면 알리지 않는다
    assert new_picks_left("", shows[:3], shows, []) and not new_picks_left("", shows, shows, [])
    assert new_picks_left("- **무료전시 0**: 가\n- 무료전시 1: 나", shows[:2], shows, []) and not new_picks_left("무료전시 0과 무료전시 1이 있어요.", shows[:2], shows, [])
    assert not new_picks_left("", shows[:3], shows, [Message(role="assistant", content="무료전시 0, 무료전시 1, 무료전시 2")])
    for region, expected in [("전국", True), ("서울, 부산", True), ("서울 양천구", False), ("서울, 그 밖의 지역 8곳", True)]:
        assert is_for(doc(f"정책명: 가\n지역: {region}", "p").model_copy(update={"source": Source.POLICY}), {"부산"}) is expected
    known = {"서울", "경기", "강남구", "송파구", "중구", "하남시", "광주", "광주시"}
    for names, places in [(["강남"], {"강남구"}), (["서울시", "경기도"], {"서울", "경기"}), (["서울 강남구"], {"서울", "강남구"}), (["하남시"], {"하남시"}), (["하남"], {"하남시"}),
                          (["서울특별시"], {"서울"}), (["광주"], {"광주"}), (["없는곳"], set()), ([], set())]:
        assert match_places(names, known) == places, (names, match_places(names, known))
    assert only_in(doc("행사명: 전시\n지역: 서울 강남구", "p"), {"강남구"}) and not only_in(doc("채용: 가\n근무지역: 서울, 부산", "p"), {"서울"}) and not only_in(doc("행사명: 전시\n지역: 서울 강남구", "p"), set())
    course = doc("훈련과정: 제과 과정\n훈련기관: 가나학원", "t")
    assert is_told(course, "제과 과정", "제과과정가나학원에서") and not is_told(course, "제과 과정", "제과과정다라학원에서")   # 이름이 같은 다른 학원의 과정은 남긴다
    assert soften_count("중구 전시는 두 곳이에요.\n모두 2건이에요.") == "중구 전시는 먼저 두 곳 소개할게요.\n모두 2건이에요."
    assert soften_count("서울 정책이 2건 있어요.[1]") == "서울 정책이 있어요.[1]" and soften_count("하루 남았어요.") == "하루 남았어요."

    def follow(line: str, cited: list[SearchHit]) -> str | None:
        return next_question(f"답[1]\n[이어서] {line}", cited, five, [Message(role="user", content="서류는 뭐야?")], "빵 배울래")
    assert follow("비용은 얼마야?[1]", five[:1]) == "비용은 얼마야?"
    assert follow("비용은 얼마야?[2]", five[:1]) is follow("비용은 얼마야?", five[:1]) is follow("서류는 뭐야?[1]", five[:1]) is None   # 안내하지 않은 공고, 근거 없음, 이미 한 질문
    assert follow("이 공고들의 신청 조건을 비교해 줘[1]", five[:1]) is None and follow("이 공고들의 신청 조건을 비교해 줘[1][2]", five[:2])
    assert has_more(MORE_QUESTION, five[:4], [], five) and not has_more(MORE_QUESTION, five[:3], [], five)

    # 프로필이 비었을 때만 가볍게 묻는 지시를 붙이고, 표시는 답에서 떼어 낸다
    systems: list[str] = []

    def fake_chat(system: str, _: list[Message]) -> LlmReply:
        systems.append(system)
        return LlmReply(text=f"끝났어요.[1]\n[더 있음] 나[2]\n{PERSONAL_MARK}", input_tokens=0, output_tokens=0)

    with patch.object(answer_module, "chat", fake_chat):
        guest, member = (answer(RagInput(question="나 돼?", today=date(2026, 12, 23), profile=p), hits, [])
                         for p in (Profile(), Profile(jobStatus=JobStatus.EMPLOYED)))
    assert guest.text == "끝났어요.[1]" and guest.personal and guest.more and [h.doc_id for h in guest.cited] == ["d1"] and GUEST in systems[0] and GUEST not in systems[1]

    old = [h.model_copy(update={"title": f"정책{n}", "past_year": 2026 if n < 3 else None}) for n, h in enumerate(hits, start=1)]

    def noted(question: str, text: str) -> str:
        with patch.object(answer_module, "chat", lambda *_: LlmReply(text=text, input_tokens=0, output_tokens=0)):
            return answer(RagInput(question=question, today=new_year, profile=Profile()), old, []).text

    assert noted("얼마야?", "가[1]") == "가[1]\n\n2026년 공고 기준이에요. 새 공고가 나왔을 수 있으니 신청 전에 확인해 보세요."
    assert "‘정책1’ 안내는 2026년 공고 기준이에요." in noted("얼마야?", "가[1] 나[3]")
    assert noted("얼마야?", "나[3]") == "나[3]"

    assert "2026년 공고 기준" in noted("작년에 퇴사했는데 돼?", "가[1]")   # 자기 사정을 말한 "작년"에도 붙인다

    course = [h.model_copy(update={"past_year": None, "source": Source.TRAINING, "url": f"https://a.kr/{n}", "started": n == 3}) for n, h in enumerate(old, start=1)]
    old = course
    assert noted("과정 있어?", "가[1]").endswith("모집이 끝났을 수 있으니 [고용24](https://a.kr/1)에서 확인해 주세요.")
    assert noted("과정 있어?", "가[1] 나[2]").count("모집이 끝났을") == 1 and "trnnCrsInf" in noted("과정 있어?", "가[1] 나[2]")
    assert noted("과정 있어?", "다[3]") == "다[3]"   # 이미 시작한 과정에는 붙이지 않는다
    assert "이미 시작한 훈련 회차: 2027-01-05" in describe_hit(1, course[2], [])
    rounds = [Round(item_id=f"i{d}", start=date(2027, 1, d), end=None) for d in (3, 4, 5)]
    training = Document(doc_id="t", source=Source.TRAINING, item_ids=["i3", "i4", "i5"], text="", meta=DocMeta(rounds=rounds))
    assert [r.item_id for r in open_rounds(training, new_year)] == ["i4", "i5"]   # 오늘 시작하는 회차는 남긴다
    assert is_named(course_name("『단기속성』 엑셀(Excel) 기초 코스"), "단기속성 엑셀 기초 코스 신청할 수 있어?")
    assert not is_named(course_name("제과기능사 실기반"), "제과 과정 추천해 줘")
    assert not is_named(course_name("『주말』 영상편집"), "주말반 영상편집 과정")   # 짧은 이름은 한 글자만 어긋나도 콕 집어 물은 것이 아니다
    assert is_common("애견미용사3급과정", {"애견미용사3급자격증"}) and not is_common("애견미용사3급속성반", {"애견미용사3급자격증"})

    papers = ["계약금: 1,392만 4,600원\n잔금: 1억 2,532만 1,400원\n접수 기간: 2026년 12월 21일 ~ 2027년 1월 5일", "제목: [261215] 청년 지원\n지원 내용: 월 30~50만원\n마감 '27.1.8."]

    def wrong(text: str, asked: str = "보증금 1000이야") -> list[Problem]:
        return [i.problem for i in verify(text, Basis(documents=papers, given="연소득: 3,600만원", asked=asked, earlier="잔금은 7억원이에요.", today=date(2026, 12, 31)))]

    for right in ("계약금과 잔금을 합치면 1억 3,924만 6,000원이에요.[1]", "월 30만 원이에요.[2]", "1월 5일까지라 5일 남았어요.[1]", "2027년 1월 8일까지예요.[2]", "보증금 1,000만원은 맞아요.[1]",
                  "[261215] 청년 지원이 있어요.[2]", "신청은 12월 21일~1월 5일이에요.[1]", "공고마다 2만 명을 뽑고 만 34세까지예요.[2]", "월 50만원을 1년 받으면 모두 600만원이에요.[2]", "잔금은 1억 2,532만 1,400원이에요.", "연소득 3,600만원은 맞아요.[1]", "월 30만원씩 받고 50만원씩 모으면 3년에 모두 2,880만원이에요.[2]", "1월 11~17일을 둘째 주로 봤어요.", "앞에서 말한 잔금은 7억원이에요.",
                  "이번 주말(2027년 1월 2~3일)에 하는 것은 없어요.[1]"):
        assert not wrong(right), right
    assert wrong("계약금은 1,392만 5,600원이에요.[1]") == [Problem.AMOUNT] and wrong("1월 6일까지예요.[1]") == [Problem.DATE]
    assert wrong("월 50만원이에요.[1]") == [Problem.AMOUNT]   # 다른 공고의 금액을 옮겨 적은 것
    assert wrong("1월 5일까지라 6일 남았어요.[1]") == [Problem.DAYS_LEFT] and wrong("있어요.[1][3]") == [Problem.NUMBER]
    assert not wrong("청년주택: 1억 3,924만 6,000원[1]", "잔금까지 합치면 얼마야?") and wrong("청년주택: 1억 3,924만 6,000원[1]") == [Problem.AMOUNT]
    assert wrong("계약금은 1,392만 4,000만원이에요.[1]") == [Problem.AMOUNT]
    assert wrong("잔금은 7억원이에요.[1]") == [Problem.AMOUNT]   # 앞 답에 있어도 번호를 댄 공고에 없으면 틀린 것이다

    def checked(*replies: str) -> tuple[Answer, list[list[Message]]]:
        left, sent = list(replies), []

        def fake(_: str, messages: list[Message]) -> LlmReply:
            sent.append(messages)
            return LlmReply(text=left.pop(0), input_tokens=1, output_tokens=1)

        paid = [hits[0].model_copy(update={"text": "지원 내용: 월 20만원"})]
        with patch.object(answer_module, "chat", fake):
            return answer(RagInput(question="얼마야?", today=date(2026, 12, 23)), paid, []), sent

    result, sent = checked("월 20만원이에요.[1]")
    assert result.text == "월 20만원이에요.[1]" and len(sent) == 1   # 맞으면 다시 부르지 않는다
    result, sent = checked("월 30만원이에요.[1]", "월 20만원이에요.[1]")
    assert result.text == "월 20만원이에요.[1]" and result.input_tokens == 2 and "문서에 없는 금액: 30만원" in sent[1][-1].content
    result, sent = checked("월 30만원이에요.[1]", "월 40만원이에요.[1]")
    assert result.text == UNVERIFIED and [h.doc_id for h in result.cited] == ["d1"] and len(sent) == 2
    result, sent = checked("모두 777만원이에요.[1]", "20만원에 이것저것 더해 모두 777만원이에요.[1]")
    assert "777만원" in result.text and len(sent) == 2   # 계산한 금액만 남았으면 답을 버리지 않는다
    print("통과")


if __name__ == "__main__":
    main()
