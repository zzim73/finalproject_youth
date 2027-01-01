"""서류를 만들던 공고의 마감이 다가오면 메일로 알린다. 메일은 MCP 도구(server.py)로 보낸다.

사용: .venv/bin/python -m app.mail.remind                       누구에게 무엇을 보낼지 보기만 한다
      .venv/bin/python -m app.mail.remind --send                보낸다
      .venv/bin/python -m app.mail.remind --send --thread 12    마감이 멀어도 이 서류로 한 통만 보낸다 (시연용, 시험 주소로만)
"""
import argparse
import asyncio
import os
import sys
from datetime import date

import psycopg
from mcp import Client, StdioServerParameters
from mcp.server.mcpserver.exceptions import ToolError
from psycopg.rows import dict_row

from .. import config
from ..docs.nodes import today_kst
from .server import test_to

DAYS = 3
SITE = os.getenv("SITE_URL", "http://localhost:8000")
NOTES = [
    "금액·마감일은 바뀔 수 있어요. 신청 전에 공고에서 한 번 더 확인해 주세요.",
    "메일을 그만 받으려면 비서의 + 버튼에서 '프로필 고치기'를 눌러 끌 수 있어요.",
]

# 마감일은 최근 공고에서 확인한 날짜를 먼저 쓰고, 없으면 우리 자료의 날짜를 쓴다
# 서류를 다 만든 공고(DONE)도 알린다: 신청은 우리 사이트 밖에서 해서 끝났는지 모른다
DUE = """
select * from (
  select distinct on (t.user_id, t.item_id) t.thread_id, t.user_id, t.item_id, i.title, i.url,
         i.region_sido, i.category, c.lclsf_nm, c.pay_amount, t.status, d.card->'docs' as docs,
         (select content::jsonb->'documents' from thread_doc f where f.thread_id = t.thread_id and f.doc_type = 'FORM' order by doc_id desc limit 1) as form_docs,
         (select array_agg(distinct doc_type) from thread_doc f where f.thread_id = t.thread_id) as made,
         case when d.card->'period'->>'kind' = '기간' then (d.card->'period'->>'end')::date else i.apply_end end as due,
         coalesce(d.card->'period'->>'kind', '') = '마감됨' as closed, coalesce(p.email_alert, false) as wants
  from thread t
  join item i using (item_id)
  join users u on u.user_id = t.user_id and u.status = 'ACTIVE' and u.deleted_at is null
  left join user_profile p on p.user_id = t.user_id
  left join policy c on c.item_id = t.item_id
  left join item_doc d on d.item_id = t.item_id and d.checked_at > now() - interval '7 days'
  where %(thread)s::bigint is null or t.thread_id = %(thread)s
  order by t.user_id, t.item_id, t.updated_at desc
) x
where %(thread)s::bigint is not null
   or (wants and not closed and due between %(today)s::date and %(today)s::date + %(days)s::int
       and not exists (select 1 from alert_log a where a.user_id = x.user_id and a.item_id = x.item_id
                       and a.alert_type = 'DEADLINE' and a.status = 'SENT'))
order by due, thread_id"""

# 보내기 전에 먼저 적는다: 도중에 꺼지거나 두 곳에서 같이 돌려도 같은 메일이 두 번 가지 않게. 실패했거나 30일이 지난 NEW만 다시 잡힌다
CLAIM = """
insert into alert_log (user_id, item_id, alert_type, status) values (%(user_id)s, %(item_id)s, %(alert_type)s, 'SENT')
on conflict (user_id, item_id, alert_type) do update set status = 'SENT', sent_at = now()
where alert_log.status = 'FAILED'
   or (alert_log.alert_type = 'NEW' and alert_log.status = 'SENT' and alert_log.sent_at < now() - interval '30 days')
returning alert_id"""


def fmt_day(d: date) -> str:
    return f"{d.month}. {d.day} ({'월화수목금토일'[d.weekday()]})"


def card_label(row: dict) -> str:
    region = (row["region_sido"] or [""])[0]
    kind = (row["lclsf_nm"] or [row["category"]])[0]
    return " · ".join(x for x in ("서울시" if region == "서울" else region, kind) if x)


def claim(db: psycopg.Connection, user_id: int, item_ids: list[str], alert_type: str) -> list[tuple[str, int]]:
    """보내기 전에 SENT로 적는다. 이미 SENT인 공고는 빼고, 새로 잡은 (item_id, alert_id)만 돌려준다"""
    got = []
    for item_id in item_ids:
        row = db.execute(CLAIM, {"user_id": user_id, "item_id": item_id, "alert_type": alert_type}).fetchone()
        if row:
            got.append((item_id, row["alert_id"]))
    db.commit()
    return got


def mark_failed(db: psycopg.Connection, alert_ids: list[int]) -> None:
    """실패한 알림들을 FAILED로 돌려 다음 실행에서 다시 보내게 한다"""
    db.execute("update alert_log set status = 'FAILED' where alert_id = any(%s)", (alert_ids,))
    db.commit()


async def call_send(mcp: Client, write, *args) -> str | None:
    """write(*args)로 메일을 써서 MCP 도구 send_mail로 보내고, 문제가 있으면 짧은 이유를 돌려준다"""
    try:
        result = await mcp.call_tool("send_mail", write(*args))
        return " ".join(c.text for c in result.content if c.type == "text") if result.is_error else None
    except Exception as e:   # 한 통이 안 가도 나머지는 보낸다
        return type(e).__name__


def mail_server() -> StdioServerParameters:
    return StdioServerParameters(command=sys.executable, args=["-m", "app.mail.server"], cwd=config.ROOT, env=dict(os.environ))


def papers(row: dict) -> str:
    """준비 서류 이름. 공고에서 찾은 목록을 먼저 쓰고, 없으면 올린 신청서에서 읽은 목록을 쓴다. 꼭 내는 것부터 세 개"""
    docs = sorted(row["docs"] or row["form_docs"] or [], key=lambda d: bool(d.get("who")) or d.get("need", "필수") != "필수")
    names = list(dict.fromkeys(" ".join(d["name"].split()) for d in docs if d.get("name")))
    return "\n".join(names[:3]) + (f"\n외 {len(names) - 3}개" if len(names) > 3 else "")


def progress(row: dict) -> str:
    """신청은 우리 사이트 밖에서 해서 제출했는지는 모른다"""
    made = row["made"] or []
    step = ("신청서 저장 완료" if row["status"] == "DONE" else "신청서 초안 저장됨" if "DRAFT" in made
            else "신청서 작성 중" if "FORM" in made else "신청서 쓰기 전")
    return f"{step}\n제출했는지 확인해 주세요"


def letter(row: dict, today: date) -> dict:
    """메일 한 통. AI가 쓰지 않고 정해진 글에 우리 자료만 넣는다. 자료에 없는 줄은 뺀다"""
    title, due = " ".join(row["title"].split()), row["due"]
    left = (due - today).days if due else None
    day = fmt_day(due) if due else ""
    if left is None:
        when, red, hello = "마감일을 확인해 주세요", "마감일은 공고에서 확인해 주세요", "만들던 신청서가 있어요"
    elif left < 0:
        when, red, hello = "마감이 지났어요", f"{day} 마감 지남", "만들던 신청서가 있어요"
    elif left == 0:
        when, red, hello = "오늘 마감이에요", f"{day} 오늘 마감", "관심 공고가 오늘 마감돼요"
    else:
        when, red, hello = f"마감 {left}일 전이에요", f"{day} 마감 · D-{left}", "관심 공고의 마감이 다가와요"
    rows = {"지원 내용": row["pay_amount"], "준비 서류": papers(row), "내 진행 상황": progress(row)}
    links = {"내 신청서 보기" if row["status"] == "DONE" else "신청서 이어 쓰기": f"{SITE}/ai/thread.html#{row['thread_id']}"}
    if (row["url"] or "").startswith(("https://", "http://")):
        links["공고 원문 보기"] = row["url"]
    card = {"label": card_label(row), "title": title, "due": red,
            "rows": {k: v for k, v in rows.items() if v}, "links": links}
    return {"user_id": row["user_id"], "subject": f"[몽땅 비서] {title} {when}", "hello": f"청년님,\n{hello}",
            "intro": "안녕하세요 청년님, 몽땅 비서예요.\n\n신청서를 만들던 공고를 다시 알려 드려요. 빠진 서류가 없는지 보고, 잊지 말고 신청해 주세요.\n\n몽땅 비서가 청년님을 응원해요!",
            "cards": [card], "notes": NOTES}


async def send_all(rows: list[dict], today: date, db: psycopg.Connection, log: bool, server) -> int:
    """보내지 못한 메일 수. log가 False면(시험) 기록을 남기지 않아 진짜 메일은 나중에 그대로 간다"""
    failed = 0
    async with Client(server) as mcp:
        for row in rows:
            claimed = claim(db, row["user_id"], [row["item_id"]], "DEADLINE") if log else []
            if log and not claimed:
                continue
            problem = await call_send(mcp, letter, row, today)
            print(f"서류 {row['thread_id']}번: {'못 보냄 - ' + problem if problem else '보냄'}")
            if problem:
                failed += 1
                if log:
                    mark_failed(db, [aid for _, aid in claimed])
    return failed


def main(argv: list[str] | None = None) -> int:
    args = argparse.ArgumentParser(description="마감 알림 메일")
    args.add_argument("--send", action="store_true", help="보기만 하지 않고 보낸다")
    args.add_argument("--thread", type=int, help="마감이 멀어도 이 서류로 한 통만 (시험 주소로만)")
    args = args.parse_args(argv)
    today = today_kst()
    with psycopg.connect(config.DATABASE_URL, connect_timeout=10, row_factory=dict_row) as db:
        rows = db.execute(DUE, {"today": today, "days": DAYS, "thread": args.thread}).fetchall()
        db.commit()
        print(f"보낼 메일 {len(rows)}통")
        if not args.send:
            for row in rows:
                mail = letter(row, today)
                card = mail["cards"][0]
                print(f"\n서류 {row['thread_id']}번 | {mail['subject']}\n{card['label']} | {card['due']}\n{card['rows']}\n{card['links']}")
            return 0
        try:
            real = test_to() is None
        except ToolError as e:
            print(e)
            return 1
        if real and args.thread:
            print("--thread는 시험 주소로만 보낼 수 있어요. .env의 MAIL_TO를 시험 주소로 바꿔 주세요.")
            return 1
        if not rows:
            return 0
        return 1 if asyncio.run(send_all(rows, today, db, real, mail_server())) else 0


if __name__ == "__main__":
    sys.exit(main())
