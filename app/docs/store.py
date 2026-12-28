"""찾아 둔 서류를 DB(item_doc 표)에서 먼저 보고, 없거나 오래됐으면 새로 찾아 넣어 둔다"""
import logging
from collections.abc import Generator
from datetime import datetime, timedelta, timezone

import psycopg
from psycopg.types.json import Jsonb

from .. import config
from .graph import find_docs


def is_fresh(status: str, checked_at: datetime, now: datetime) -> bool:
    """공고는 바뀔 수 있어 7일만 믿는다. 못찾음은 사이트가 잠깐 안 열린 것일 수 있어 하루만"""
    return now - checked_at < timedelta(days=1 if status == "못찾음" else 7)


def get_docs(no: str) -> Generator[tuple[str, dict], None, dict | None]:
    """정책 번호 → 인계 카드. 없는 번호면 None. 새로 찾는 동안에는 지금 하는 일을 내보낸다"""
    # shortcut: 같은 정책을 동시에 처음 물으면 둘 다 새로 찾는다, 사용자가 많아지면 한 명만 찾게 하기
    saved = load(no)
    if saved and is_fresh(saved[0]["status"], saved[1], datetime.now(timezone.utc)):
        return saved[0]
    card = yield from find_docs(no)
    if card:
        try:
            save(no, card)
        except psycopg.Error:   # 저장을 못 해도 찾은 서류는 보여 준다
            logging.exception("찾은 서류를 저장하지 못함: %s", no)
    return card


def load(no: str) -> tuple[dict, datetime] | None:
    with psycopg.connect(config.DATABASE_URL, connect_timeout=10) as db:
        return db.execute("select card, checked_at from item_doc where item_id = %s", (f"policy:{no}",)).fetchone()


def save(no: str, card: dict) -> None:
    with psycopg.connect(config.DATABASE_URL, connect_timeout=10) as db:
        db.execute("""insert into item_doc (item_id, card) values (%s, %s)
                      on conflict (item_id) do update set card = excluded.card, checked_at = now()""", (f"policy:{no}", Jsonb(card)))
