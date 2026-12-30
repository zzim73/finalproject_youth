"""로그인한 사람의 첫 화면에 보여 줄 질문. 지금 신청할 수 있는 정책이 있는 질문만 내놓고, 자격으로 고르는 일은 Spring이 한다.
AI를 부르지 않는다. 화면을 여는 것만으로 프로필이 바깥에 나가지 않게 하려는 것이다"""
import re
from datetime import date

from pydantic import BaseModel

from .schemas import Document, Interest, Source
from .search import is_open


class Topic(BaseModel):
    label: str
    question: str
    interest: Interest
    policy: str   # 이 질문에 답할 수 있는 정책 이름의 정규식


class Starter(BaseModel):
    """질문 하나와 그 답이 되는 공고들. 화면에 나온 순서로 같은 조건이면 앞의 것이 먼저다"""
    label: str
    question: str
    interest: Interest
    item_ids: list[str]
    apply_end: date | None   # 이 공고들 중 가장 이른 마감. 상시면 비운다


# shortcut: 정책 이름을 질문에 그대로 넣으면 "청년정책 전달체계 개선 신청할 수 있어?"처럼 어색해서 사람이 적었다.
# 새 정책은 여기에 이름이 맞아야 나온다. 정책이 크게 바뀌면 한 줄씩 더한다
# 한부모, 자립준비청년, 고립·은둔, 채무처럼 처지가 드러나는 정책은 일부러 넣지 않았다
TOPICS = [
    Topic(label="월세", interest=Interest.HOUSING, question="청년 월세 지원받을 수 있어?", policy=r"청년 ?월세 ?(?:한시 ?특별)?지원"),
    Topic(label="전세", interest=Interest.HOUSING, question="전세보증보험 보증료 지원받을 수 있어?", policy=r"보증료 지원"),
    Topic(label="저축", interest=Interest.HOUSING, question="청년 청약통장은 어떤 혜택이 있어?", policy=r"청약통장"),
    Topic(label="계약", interest=Interest.HOUSING, question="전월세 계약할 때 도와주는 서비스 있어?", policy=r"안심계약"),
    Topic(label="자격증", interest=Interest.JOB, question="자격증 시험 응시료 지원받을 수 있어?", policy=r"응시료"),
    Topic(label="면접", interest=Interest.JOB, question="면접 정장을 무료로 빌릴 수 있어?", policy=r"취업날개"),
    Topic(label="구직", interest=Interest.JOB, question="국민취업지원제도는 어떤 걸 지원해 줘?", policy=r"국민취업지원제도"),
    Topic(label="인턴", interest=Interest.JOB, question="청년 인턴은 어디에서 신청해?", policy=r"청년인턴"),
    Topic(label="창업", interest=Interest.JOB, question="창업 아이디어만 있어도 지원받을 수 있어?", policy=r"IP 디딤돌"),
    Topic(label="장학금", interest=Interest.EDUCATION, question="이공계 대학생이 받을 수 있는 장학금 있어?", policy=r"이공계 우수학생"),
    Topic(label="부트캠프", interest=Interest.EDUCATION, question="대학에서 하는 첨단산업 부트캠프는 어떤 거야?", policy=r"부트캠프"),
    Topic(label="교통", interest=Interest.WELFARE, question="교통비 할인받는 방법 있어?", policy=r"K-패스|기후동행카드"),
    Topic(label="문화", interest=Interest.CULTURE, question="공연 볼 때 쓸 수 있는 청년 지원 있어?", policy=r"청년문화패스"),
    Topic(label="문화", interest=Interest.CULTURE, question="청년이면 박물관이나 공연장에서 할인돼?", policy=r"문화시설 청년할인"),
    Topic(label="생활", interest=Interest.PARTICIPATION, question="서울살이에 필요한 생활 정보를 배울 수 있어?", policy=r"서울생활꿀팁"),
    Topic(label="해외", interest=Interest.PARTICIPATION, question="국제기구 인턴 파견은 어떻게 신청해?", policy=r"국제기구 인턴|지역기구 인턴"),
]


def starters(docs: list[Document], today: date) -> list[Starter]:
    opened = [d for d in docs if d.source is Source.POLICY and is_open(d, today)]
    found: list[Starter] = []
    for topic in TOPICS:
        # 정책 정보가 없는 문서는 이름을 알 수 없어 뺀다
        matched = [d for d in opened if d.meta.policy and re.search(topic.policy, d.meta.policy.name)]
        if matched:
            ends = [d.meta.apply_end for d in matched if d.meta.apply_end]
            found.append(Starter(label=topic.label, question=topic.question, interest=topic.interest,
                                 item_ids=[i for d in matched for i in d.item_ids], apply_end=min(ends, default=None)))
    return found
