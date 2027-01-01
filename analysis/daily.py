"""하루 한 번 API 수집 → 전처리 → DB 비교·적재 → pay_to → 알림 메일까지 차례로 돌린다.

사용: .venv/bin/python analysis/daily.py                    비교 수만 보고 DB에는 안 쓴다
      .venv/bin/python analysis/daily.py --apply            DB에 넣고 pay_to·메일 발송까지
      .venv/bin/python analysis/daily.py --no-collect       API를 안 받고 이미 받아 둔 파일로
"""
import argparse
import importlib
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import psycopg

DIR = Path(__file__).resolve().parent
ROOT = DIR.parent
for _p in (str(DIR), str(ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import app.config  # noqa: E402, F401  (.env 로드)
import load  # noqa: E402
import pipeline  # noqa: E402

KST = timezone(timedelta(hours=9))
LOCK_KEY = 20260417   # daily.py 중복 실행 방지용 트랜잭션 잠금 번호
DETAIL_SOURCES = {"policy", "housing_rent", "housing_sale"}
IDX_ID = load.ITEM_COLS.index("item_id")
IDX_END = load.ITEM_COLS.index("apply_end")
IDX_HASH = load.ITEM_COLS.index("content_hash")
INSERT_RUN = ("INSERT INTO ingest_run (source, started_at, finished_at, row_count, status, message) "
              "VALUES (%s, %s, %s, %s, %s, %s)")


def _as_date(v) -> date | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v)[:10])


def compare_source(source: str, existing_rows, items, today: date) -> dict:
    """DB의 기존 행과 이번 수집 행을 item_id 기준으로 비교한다."""
    existing = {iid: (_as_date(end), h, bool(active)) for iid, end, h, active in existing_rows}
    incoming = {row[IDX_ID]: (_as_date(row[IDX_END]), row[IDX_HASH]) for row in items}
    new_ids = [iid for iid in incoming if iid not in existing]
    reopened_ids = (
        [iid for iid, (new_end, _) in incoming.items()
         if iid in existing and existing[iid][0] is not None and existing[iid][0] < today
         and new_end is not None and new_end >= today]
        if source in DETAIL_SOURCES else []
    )
    changed = sum(1 for iid, (_, h) in incoming.items() if iid in existing and existing[iid][1] != h)
    missing = sum(1 for iid, (_, _, active) in existing.items() if active and iid not in incoming)
    # 끝난 공고는 API에서 자연히 빠지므로 마감 전(또는 날짜 없음) 활성 수만 급감 기준으로 삼는다
    active_count = sum(1 for end, _, active in existing.values() if active and (end is None or end >= today))
    return {
        "new": new_ids,
        "reopened": reopened_ids,
        "changed": changed,
        "off": 0 if source == "policy" else missing,
        "missing": missing,
        "total": len(items),
        "active": active_count,
    }


def skip_reason(src: str, diff: dict, failed_collect: set[str]) -> str | None:
    """건너뛸 출처면 이유 글자를, 넣을 출처면 None을 돌려준다."""
    reasons = []
    if src in failed_collect:
        reasons.append("수집 실패")
    if diff["active"] > 0 and diff["total"] * 2 < diff["active"]:
        reasons.append(f"건수 급감 ({diff['total']} < {diff['active']}/2)")
    return ", ".join(reasons) if reasons else None


def run_message(source: str, diff: dict) -> str:
    """ingest_run.message(JSON). 정책·주거만 new/reopened 목록을 담고 나머지는 수만 담는다."""
    if source in DETAIL_SOURCES:
        payload = {"new": diff["new"], "reopened": diff["reopened"], "changed": diff["changed"], "off": diff["off"]}
    else:
        payload = {"new": len(diff["new"]), "reopened": len(diff["reopened"]), "changed": diff["changed"], "off": diff["off"]}
    return json.dumps(payload, ensure_ascii=False)


def sync_db(apply: bool, failed_collect: set[str], today: date) -> tuple[bool, list[str]]:
    """DB와 비교하고, apply면 같은 트랜잭션에서 적재와 ingest_run 기록까지 끝낸다."""
    prepared = {}
    for src in load.TABLES:
        try:
            prepared[src] = load.statements(src)
        except FileNotFoundError:
            if src not in failed_collect:
                raise
    started_at = datetime.now(KST)
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=10) as db, db.cursor() as cur:
        # shortcut: 수집·전처리 구간은 잠그지 않고 적재 트랜잭션만 잠근다, 여러 대에서 동시에 돌리면 세션 잠금 추가
        if apply and not cur.execute("SELECT pg_try_advisory_xact_lock(%s)", (LOCK_KEY,)).fetchone()[0]:
            print("다른 daily.py가 이미 돌고 있어 멈춥니다.")
            return False, []
        diffs, keep, skipped = {}, [], {}
        for src in load.TABLES:
            source = load.ITEM[src][0]
            existing = cur.execute(
                "SELECT item_id, apply_end, content_hash, is_active FROM item WHERE source = %s",
                (source,),
            ).fetchall()
            items = prepared[src][1] if src in prepared else []
            diff = compare_source(source, existing, items, today)
            diffs[src] = diff
            reason = skip_reason(src, diff, failed_collect)
            off_text = f"API에서 내려감(그대로 둠) {diff['missing']:4d}" if source == "policy" else f"꺼짐 {diff['off']:4d}"
            line = (f"{source:13s} 전체 {diff['total']:5d} | 새로 {len(diff['new']):4d} | "
                    f"다시열림 {len(diff['reopened']):3d} | 바뀜 {diff['changed']:4d} | {off_text}")
            if reason:
                skipped[src] = reason
                print(f"{line}  -> 건너뜀 ({reason})")
            else:
                keep.append(src)
                print(line)
        if not apply:
            return True, list(skipped)
        load.load_sources(cur, keep, prepared)
        finished_at = datetime.now(KST)
        for src in load.TABLES:
            source = load.ITEM[src][0]
            if src in skipped:
                cur.execute(INSERT_RUN, (source, started_at, finished_at, 0, "SKIPPED", skipped[src]))
            else:
                diff = diffs[src]
                cur.execute(INSERT_RUN, (source, started_at, finished_at, diff["total"], "SUCCESS", run_message(source, diff)))
    return True, list(skipped)


def run_after() -> bool:
    """적재가 끝난 뒤 pay_to → 새 공고 메일 → 마감 알림 메일을 차례로 돌린다. 불러오기나 실행이 실패해도 다음은 돈다."""
    ok = True
    for name, argv in (
        ("pay_to", None),
        ("app.mail.news", ["--send"]),
        ("app.mail.remind", ["--send"]),
    ):
        try:
            mod = importlib.import_module(name)
            code = mod.main() if argv is None else mod.main(argv)
            if code:
                ok = False
        except (Exception, SystemExit) as e:
            print(f"[{name}] 오류: {type(e).__name__}")
            ok = False
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="매일 데이터 업데이트와 알림 메일")
    parser.add_argument("--apply", action="store_true", help="DB에 넣고 pay_to와 알림 메일까지 보낸다")
    parser.add_argument("--no-collect", action="store_true", help="API 수집을 건너뛰고 이미 받아 둔 파일로 처리한다")
    args = parser.parse_args(argv)
    try:
        failed_collect = set(pipeline.run(do_collect=not args.no_collect))
    except (Exception, SystemExit) as e:
        print(f"수집·전처리 오류: {type(e).__name__}")
        return 1
    try:
        ok, skipped = sync_db(args.apply, failed_collect, datetime.now(KST).date())
    except (Exception, SystemExit) as e:
        print(f"DB 처리 오류: {e if isinstance(e, SystemExit) else type(e).__name__}")   # SystemExit의 글은 load.py가 쓴 안내다
        return 1
    if not ok:
        return 1
    after_ok = run_after() if args.apply else True
    return 1 if (skipped or not after_ok) else 0


if __name__ == "__main__":
    sys.exit(main())
