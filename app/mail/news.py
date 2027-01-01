"""관심 분야에 새로 올라온 공고나 다시 열린 공고를 메일로 알린다. 메일은 MCP 도구(server.py)로 보낸다.

사용: .venv/bin/python -m app.mail.news           누구에게 무엇을 보낼지 보기만 한다
      .venv/bin/python -m app.mail.news --send    보낸다
"""
import argparse
import asyncio
import json
import sys
from datetime import date

import psycopg
from mcp import Client
from mcp.server.mcpserver.exceptions import ToolError
from psycopg.rows import dict_row

from .. import config
from ..docs.nodes import today_kst
from .remind import NOTES, call_send, card_label, claim, fmt_day, mail_server, mark_failed
from .server import test_to

MAX_CARDS = 5

TODAY_RUNS = """
select message from ingest_run
where status = 'SUCCESS'
  and source in ('policy', 'housing_rent', 'housing_sale')
  and (started_at at time zone 'Asia/Seoul')::date = %(today)s"""

FAILED_LOGS = """
select user_id, item_id from alert_log
where alert_type = 'NEW' and status = 'FAILED'"""

ALREADY_SENT = """
select user_id, item_id from alert_log
where alert_type = 'NEW' and status = 'SENT'
  and item_id = any(%(ids)s)
  and sent_at >= now() - interval '30 days'"""

USERS = """
select u.user_id, p.birth_date, p.region_sido, p.region_gu, p.interests
from users u
join user_profile p on p.user_id = u.user_id
where u.status = 'ACTIVE'
  and u.deleted_at is null
  and p.email_alert is true
  and coalesce(array_length(p.interests, 1), 0) > 0
order by u.user_id"""

ITEMS = """
select i.item_id, i.source, i.category, i.title, i.url,
       i.region_sido, i.region_gu, i.age_min, i.age_max,
       i.apply_start, i.apply_end, i.always_open, i.is_active,
       p.lclsf_nm, p.mclsf_nm, p.pay_amount, p.biz_prd_end_ymd,
       coalesce(hr.pblanc_id, hs.pblanc_id) as pblanc_id
from item i
left join policy p on p.item_id = i.item_id
left join housing_rent hr on hr.item_id = i.item_id
left join housing_sale hs on hs.item_id = i.item_id
where i.item_id = any(%(ids)s)
  and i.is_active
  and i.source in ('policy', 'housing_rent', 'housing_sale')
  and (
      (i.source = 'policy' and (coalesce(i.apply_end, p.biz_prd_end_ymd) is null or coalesce(i.apply_end, p.biz_prd_end_ymd) >= %(today)s))
      or (i.source in ('housing_rent', 'housing_sale') and (i.apply_end is null or i.apply_end >= %(today)s))
  )"""


def parse_fresh_ids(messages) -> set[str]:
    """ingest_run.message(JSON) 목록에서 new와 reopened 공고 번호를 모은다."""
    ids: set[str] = set()
    for msg in messages:
        if not msg:
            continue
        data = json.loads(msg) if isinstance(msg, str) else msg
        for key in ("new", "reopened"):
            val = data.get(key)
            if isinstance(val, list):
                ids.update(val)
    return ids


def item_fields(item: dict) -> set[str]:
    """공고의 분야를 프로필 interests 이름으로 바꾼다."""
    if item["source"] in ("housing_rent", "housing_sale"):
        return {"주거"}
    fields: set[str] = set()
    mclsf = [m for m in (item.get("mclsf_nm") or []) if m]
    for v in item.get("lclsf_nm") or []:
        if not v:
            continue
        if v == "일자리":
            fields.add("일자리")
        if v == "주거":
            fields.add("주거")
        if "교육" in v:
            fields.add("교육·훈련")
        if "참여" in v:
            fields.add("참여·교류")
        if "금융" in v or "복지" in v:
            if any("문화" in m or "예술" in m for m in mclsf):
                fields.add("문화")
            if not mclsf or any("문화" not in m and "예술" not in m for m in mclsf):
                fields.add("금융·복지")
    return fields


def match_region(user: dict, item: dict) -> bool:
    """전국이면 통과, 아니면 시도 일치 + 구가 둘 다 있을 때만 구 일치. 프로필 시도가 비었으면 전국만."""
    sidos = set(item.get("region_sido") or [])
    if "전국" in sidos:
        return True
    u_sido = (user.get("region_sido") or "").strip()
    if not u_sido or u_sido not in sidos:
        return False
    gus = set(item.get("region_gu") or [])
    u_gu = (user.get("region_gu") or "").strip()
    return not (gus and u_gu and u_gu not in gus)


def age_on(birth: date, today: date) -> int:
    return today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))


def match_age(user: dict, item: dict, today: date) -> bool:
    """만 나이가 age_min~age_max 안인지 확인. 프로필이나 공고 값이 비었으면 통과."""
    birth = user.get("birth_date")
    if birth is None:
        return True
    age = age_on(birth, today)
    if item.get("age_min") is not None and age < item["age_min"]:
        return False
    if item.get("age_max") is not None and age > item["age_max"]:
        return False
    return True


def end_date(item: dict) -> date | None:
    return (item.get("apply_end") or item.get("biz_prd_end_ymd")) if item["source"] == "policy" else item.get("apply_end")


def is_open(item: dict, today: date) -> bool:
    if not item.get("is_active", True):
        return False
    end = end_date(item)
    return end is None or end >= today


def group_items(items: list[dict]) -> list[dict]:
    """주거 공고는 같은 (source, pblanc_id)를 한 장으로 묶는다. pblanc_id가 없으면 item_id로 구분한다."""
    # shortcut: 이미 알린 공고에 단지가 나중에 더해지면 한 번 더 간다, 잦으면 pblanc_id로도 거르기
    seen, out = set(), []
    for it in items:
        key = (it["source"], it["pblanc_id"]) if it["source"] in ("housing_rent", "housing_sale") and it.get("pblanc_id") else ("id", it["item_id"])
        if key not in seen:
            seen.add(key)
            out.append(it)
    return out


def matches(user: dict, item: dict, today: date) -> bool:
    return (bool(set(user.get("interests") or []) & item_fields(item))
            and is_open(item, today)
            and match_region(user, item)
            and match_age(user, item, today))


def build_batches(users: list[dict], items: list[dict], fresh_ids: set[str], retry_pairs: list[tuple[int, str]],
                  already_sent: set[tuple[int, str]], today: date) -> list[tuple[int, list[dict]]]:
    """회원별로 보낼 공고 목록을 만든다. 마감이 가까운 순(없는 것은 뒤)."""
    by_id = {it["item_id"]: it for it in items}
    retry_by_user: dict[int, set[str]] = {}
    for uid, iid in retry_pairs:
        retry_by_user.setdefault(uid, set()).add(iid)
    batches = []
    for user in users:
        uid = user["user_id"]
        if not user.get("interests"):
            continue
        cand_ids = fresh_ids | retry_by_user.get(uid, set())
        matched = [
            by_id[iid] for iid in cand_ids
            if iid in by_id and (uid, iid) not in already_sent and matches(user, by_id[iid], today)
        ]
        if matched:
            matched.sort(key=lambda it: (end_date(it) is None, end_date(it) or date.max, it["item_id"]))
            batches.append((uid, matched))
    return batches


def card(item: dict, today: date) -> dict:
    """새 공고 카드 한 장."""
    title = " ".join(item["title"].split())
    start, end = item.get("apply_start"), item.get("apply_end")
    if start and start > today:
        due = f"{fmt_day(start)}부터 신청"
    elif end:
        left = (end - today).days
        due = f"{fmt_day(end)} 오늘 마감" if left == 0 else f"{fmt_day(end)} 마감 · D-{left}"
    elif item.get("always_open"):
        due = "상시 신청"
    else:
        due = "신청 기간은 공고에서 확인해 주세요"
    rows = {"지원 내용": item["pay_amount"]} if item.get("pay_amount") else {}
    links = {"공고 원문 보기": item["url"]} if (item.get("url") or "").startswith(("https://", "http://")) else {}
    return {"label": card_label(item), "title": title, "due": due, "rows": rows, "links": links}


def letter(user_id: int, items: list[dict], today: date) -> dict:
    """회원 한 명에게 보낼 새 공고 메일 한 통. 주거는 공고 단위로 묶고 최대 5장까지 카드로 넣는다."""
    shown = group_items(items)
    extra = max(0, len(shown) - MAX_CARDS)
    intro = "안녕하세요 청년님, 몽땅 비서예요.\n\n관심 분야에 새로 올라온 공고를 모아 드려요. 마감일을 보고 관심 있는 공고를 확인해 주세요."
    if extra:
        intro += f"\n\n마감이 가까운 {MAX_CARDS}개를 먼저 보여 드려요. 이 밖에 {extra}개가 더 있어요."
    return {
        "user_id": user_id,
        "subject": f"[몽땅 비서] 관심 분야에 새 공고 {len(shown)}개가 올라왔어요",
        "hello": "청년님,\n관심 분야에 새 공고가 올라왔어요",
        "intro": intro,
        "cards": [card(it, today) for it in shown[:MAX_CARDS]],
        "notes": NOTES,
    }


def load_batches(db: psycopg.Connection, today: date) -> list[tuple[int, list[dict]]]:
    """오늘의 새 공고와 어제 실패한 공고를 모아 회원별 발송 목록을 만든다."""
    run_rows = db.execute(TODAY_RUNS, {"today": today}).fetchall()
    fresh_ids = parse_fresh_ids(r["message"] for r in run_rows)
    failed_rows = db.execute(FAILED_LOGS).fetchall()
    retry_pairs = [(r["user_id"], r["item_id"]) for r in failed_rows]
    all_ids = sorted(fresh_ids | {iid for _, iid in retry_pairs})
    if not all_ids:
        return []
    already_sent = {(r["user_id"], r["item_id"]) for r in db.execute(ALREADY_SENT, {"ids": all_ids}).fetchall()}
    users = db.execute(USERS).fetchall()
    items = db.execute(ITEMS, {"ids": all_ids, "today": today}).fetchall()
    return build_batches(users, items, fresh_ids, retry_pairs, already_sent, today)


async def send_all(batches: list[tuple[int, list[dict]]], today: date, db: psycopg.Connection, log: bool, server) -> int:
    """보내지 못한 메일 수. log가 False면(시험 주소) alert_log에 아무 기록도 안 한다."""
    # shortcut: 두 프로세스가 동시에 돌면 같은 회원에게 다른 공고가 나뉘어 갈 수 있다, 동시 실행이 필요하면 회원별 잠금 추가
    failed = 0
    async with Client(server) as mcp:
        for user_id, items in batches:
            if log:
                claimed = claim(db, user_id, [it["item_id"] for it in items], "NEW")
                if not claimed:
                    continue
                claimed_ids = {iid for iid, _ in claimed}
                items = [it for it in items if it["item_id"] in claimed_ids]
            else:
                claimed = []
            shown = group_items(items)
            problem = await call_send(mcp, letter, user_id, shown, today)
            print(f"회원 {user_id}: {'못 보냄 - ' + problem if problem else f'보냄 ({len(shown)}개)'}")
            if problem:
                failed += 1
                if log:
                    mark_failed(db, [aid for _, aid in claimed])
    return failed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="관심 분야 새 공고 알림 메일")
    parser.add_argument("--send", action="store_true", help="보기만 하지 않고 보낸다")
    args = parser.parse_args(argv)
    today = today_kst()
    with psycopg.connect(config.DATABASE_URL, connect_timeout=10, row_factory=dict_row) as db:
        batches = load_batches(db, today)
        db.commit()
        print(f"보낼 메일 {len(batches)}통")
        if not args.send:
            for user_id, items in batches:
                shown = group_items(items)
                mail = letter(user_id, shown, today)
                print(f"\n회원 {user_id} | {mail['subject']}")
                for c in mail["cards"]:
                    print(f"  - {c['label']} | {c['title']} | {c['due']}")
                if len(shown) > MAX_CARDS:
                    print(f"  이 밖에 {len(shown) - MAX_CARDS}개가 더 있어요")
            return 0
        try:
            real = test_to() is None
        except ToolError as e:
            print(e)
            return 1
        if not batches:
            return 0
        return 1 if asyncio.run(send_all(batches, today, db, real, mail_server())) else 0


if __name__ == "__main__":
    sys.exit(main())
