"""현금·현금성 정책의 글을 AI가 한 번 읽고 '누가 돈을 받는지'를 policy.pay_to에, '얼마를 받는지'를 policy.pay_amount에 적는다. 비서의 맞는 지원금 목록에 쓴다.

사용: .venv/bin/python analysis/pay_to.py [--dry]   load.py가 끝에 알아서 부른다. 마감 전이고 아직 안 적힌 정책만 읽는다 (--dry: DB에 안 적고 보기만)
"""
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

import psycopg
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import config  # noqa: E402

RULE = """청년 정책 하나를 읽고, 신청하는 '사람'이 돈을 받는지와 누가 받는지를 고른다. 공고에 적힌 내용만 본다. 위에서부터 차례로 보고 먼저 맞는 것을 고른다.

1. 안 받음: 신청한 사람에게 돈이 오지 않는다.
   - 돈을 기업·사업주·대학·대학원·기관·지자체가 받는다. 대학이나 기관을 골라 운영비를 주는 사업은 그 안에 학생 장학금이 있어도 여기다. 기업에만 인건비를 주는 인턴도 여기다.
   - 돈이 아니라 교육, 상담·돌봄 서비스, 할인, 싼 식사, 물건 대여, 기숙사·임대주택, 저축·청약 통장의 이자, 세금 감면, 대출·보증, 보험 가입, 취업해서 받는 월급이다. 정해진 상담·돌봄·교육에만 쓰는 바우처나 크레딧도 여기다(수당이 같이 나오면 돈으로 본다).
   - 돈으로 보는 것: 통장에 들어오는 돈, 수당, 장학금, 낸 돈을 돌려주거나 대신 내 주는 것(월세·응시료·교통비·보험료·훈련비), 넣은 돈만큼 정부가 더 얹어 주는 적금, 문화이용권처럼 일정 금액이 들어 있어 본인이 골라 쓰는 카드(쓸 곳이 정해져 있어도 돈으로 본다).
2. 학생: 지금 학교에 다니는 학생(고등학생·대학생·대학원생)이나 막 졸업한 학생만 받는다.
3. 사업자: 이미 사업이나 농사를 하고 있거나 창업하려는 사람만 받는다. 어업은 4번이다.
4. 특별: 아래처럼 드문 상황이나 정해진 직업인 사람만 받는다.
   - 자립준비청년, 쉼터·시설 퇴소, 가족돌봄, 한부모, 자녀를 키우는 부모, 수급 가구, 고시원·쪽방 거주, 장애, 경계선 지능, 자살 시도, 보훈 대상
   - 군인·사회복무요원, 예술인, 어업인
   - 고용보험에 들었다가 실직해 구직급여를 받는(받던) 사람
5. 개인: 나머지. 나이·지역·소득·재산·미취업·재직·무주택 같은 보통 조건만 있다. 여러 유형 중 하나라도 보통 청년이 돈을 받을 수 있으면 여기다."""


class PayTo(BaseModel):
    reason: str = Field(description="누가 무엇을 받는지 공고의 말로 한 문장")
    pay_to: Literal["안 받음", "학생", "사업자", "특별", "개인"]
    amount: str = Field(description="신청한 사람이 받는 돈을 25자 안으로. 예: '월 20만원씩 최대 12개월', '응시료의 50%', '최대 200만원'. 유형이 여럿이면 가장 많이 받는 유형. "
                                    "소득·재산·보증금 조건이나 기업·기관이 받는 돈, 본인이 내는 돈은 적지 않는다. 받는 금액이 글에 없거나 분명하지 않으면 빈 글")


def checked(amount: str, text: str) -> str:
    """글에 없는 숫자가 하나라도 있으면 지어낸 금액일 수 있어서 비운다"""
    nums = lambda t: set(re.findall(r"\d+(?:\.\d+)?", t.replace(",", "")))
    return amount.strip() if nums(amount) <= nums(text) else ""


assert checked("월 20만원", "매월 20만원 지급") == "월 20만원" and checked("월 30만원", "매월 20만원 지급") == ""


SQL = """
    select i.item_id, i.title, i.org, p.plcy_expln_cn, p.plcy_sprt_cn, p.add_aply_qlfc_cnd_cn, p.ptcp_prp_trgt_cn, p.etc_mttr_cn,
           array_to_string(p.school_cd_nm, ', '), array_to_string(p.job_cd_nm, ', ')
    from item i join policy p on p.item_id = i.item_id
    where i.is_active and i.cash_type in ('현금', '현금성') {todo}
      and (coalesce(i.apply_end, p.biz_prd_end_ymd) is null
           or coalesce(i.apply_end, p.biz_prd_end_ymd) >= (now() at time zone 'Asia/Seoul')::date)
    order by i.item_id desc"""
NAMES = ("제목", "기관", "설명", "지원 내용", "추가 자격", "참여 제한", "기타", "학력 칸", "취업 상태 칸")


def main():
    dry = "--dry" in sys.argv
    # shortcut: 이미 적힌 정책은 글이 바뀌어도 다시 안 읽는다. 바뀌는 일이 잦으면 item.content_hash도 같이 적어 비교하기
    with psycopg.connect(config.DATABASE_URL) as db:
        rows = db.execute(SQL.format(todo="" if dry else "and (p.pay_to is null or p.pay_amount is null)")).fetchall()
    ai = ChatOpenAI(model=config.OPENAI_MODEL, api_key=config.OPENAI_API_KEY, reasoning_effort="low", timeout=60).with_structured_output(PayTo)

    def read(row):
        text = "\n".join(f"{name}: {v}" for name, v in zip(NAMES, row[1:]) if v)
        a = ai.invoke([("system", RULE), ("human", text)])
        a.amount = checked(a.amount, text)
        return row[0], row[1], a

    with ThreadPoolExecutor(8) as pool:
        got = list(pool.map(read, rows))
    for item_id, title, a in got:
        print(item_id, a.pay_to, a.amount or "-", title, a.reason, sep=" | ")
    if not dry:
        with psycopg.connect(config.DATABASE_URL) as db:
            db.cursor().executemany("update policy set pay_to = coalesce(pay_to, %s), pay_amount = %s where item_id = %s", [(a.pay_to, a.amount, i) for i, _, a in got])
    print(f"{len(got)}개{' (보기만, DB에 안 적음)' if dry else ' 적음'}")


if __name__ == "__main__":
    main()
