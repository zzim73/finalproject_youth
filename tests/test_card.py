import unittest
from datetime import date

from app.rag.card import Label, Tone, card
from app.rag.schemas import Round, SearchHit, Source

TODAY = date(2026, 12, 31)


def show(source: Source, text: str, rounds: list[Round] | None = None, started: bool = False):
    made = card(SearchHit(doc_id="d", source=source, item_ids=["i"], title="공고", url=None, text=text, rounds=rounds or [], started=started), TODAY)
    return made.status, {f.label: f.value for f in made.facts}


class CardTest(unittest.TestCase):
    def test_policy(self):
        status, facts = show(Source.POLICY, "정책명: 월세\n지역: 서울\n설명: 가\n지원 내용: 추진근거\n2022. 8. 월 20만원 → 월 30만원 증액\n연소득 5,000만원 이하\nㅇ월 20만원씩 12개월\n나이: 만 19세 ~ 39세\n추가 자격: 무주택\n신청 기간: 2026년 12월 1일 ~ 2027년 1월 4일")
        self.assertEqual((status.text, status.tone), ("4일 남음", Tone.SOON))
        self.assertEqual(facts, {Label.BENEFIT: "월 20만원씩 12개월", Label.APPLY: "2026년 12월 1일 ~ 2027년 1월 4일",
                                 Label.RULES: "만 19세 ~ 39세 · 그 밖의 조건은 공고 확인", Label.REGION: "서울"})

    def test_value_missing(self):
        """금액도 기간도 없으면 그 줄을 빼고, 받는 중인지 모른다고 한다"""
        status, facts = show(Source.POLICY, "정책명: 상담\n지역: 전국\n지원 내용: 상담을 해 줘요")
        self.assertEqual((status.tone, facts), (Tone.CHECK, {Label.REGION: "전국"}))

    def test_status(self):
        for period, text in [("상시 신청", "상시 신청"), ("신청 마감", "마감"), ("2026년 1월 1일 ~ 2026년 12월 30일", "마감"), ("2026년 1월 1일 ~ 2026년 12월 31일", "오늘 마감"),
                             ("2027년 1월 2일 ~ 2027년 1월 3일", "접수 예정"), ("2026년 1월 1일 ~ 2027년 3월 1일", "접수 중"), ("2026년 1월 1일부터", "기간 확인 필요"), ("2027년 1월 7일까지", "7일 남음")]:
            self.assertEqual(show(Source.POLICY, f"정책명: 가\n신청 기간: {period}")[0].text, text, period)

    def test_other_kinds(self):
        rounds = [Round(item_id="a", start=date(2027, 1, 4), end=date(2027, 3, 8)), Round(item_id="b", start=date(2027, 2, 1), end=None)]
        status, facts = show(Source.TRAINING, "훈련과정: 가\n훈련기관: 나학원\n지역: 서울 강동구\n수업: 주중\n훈련비: 84만원", rounds)
        self.assertEqual((status.text, facts[Label.PERIOD], facts[Label.PLACE]), ("모집 확인 필요", "2027년 1월 4일 ~ 3월 8일 · 주중 · 다른 회차 1개", "나학원 · 서울 강동구"))
        status, facts = show(Source.CULTURE, "행사명: 전시\n지역: 서울 중구\n행사 기간: 2026년 12월 31일 ~ 2026년 12월 31일\n요금: 무료")
        self.assertEqual((status.text, facts[Label.PERIOD], facts[Label.FEE]), ("오늘까지", "2026년 12월 31일", "무료"))
        _, facts = show(Source.HOUSING_SALE, "주택 공고: 가\n지역: 서울, 부산, 대구, 인천\n계약금: 500만원\n잔금: 1억원\n접수 기간: 2026년 12월 1일 ~ 2027년 1월 5일")
        self.assertEqual((facts[Label.PRICE], facts[Label.REGION]), ("계약금 500만원 · 잔금 1억원", "서울, 부산, 대구 외 1곳"))


if __name__ == "__main__":
    unittest.main()
