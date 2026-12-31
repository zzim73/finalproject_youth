"""터미널 실행 (프로젝트 루트에서)

.venv/bin/python -m app.rag.run --question "질문" --today 2026-12-23 [--profile '{"regionGu": "마포구"}']
.venv/bin/python -m app.rag.run --ids I1 I3 N1
.venv/bin/python -m app.rag.run --all
"""
import argparse
import sys
import time
from datetime import date, datetime

from .. import config
from .answer import answer, told_before
from .route import choose_sources
from .schemas import ChoiceResult, EvalCase, Profile, RunRecord
from .search import mentioned, search
from .shortlist import shortlist
from .understand import understand

RAG_DATA = config.DATA / "rag"
EVAL_PATH = RAG_DATA / "eval_inputs.jsonl"
RUNS_DIR = RAG_DATA / "runs"
SINGLE_ID = "직접 입력"


def run_case(case: EvalCase) -> RunRecord:
    record = RunRecord(id=case.id, model=config.OPENAI_MODEL)
    print(f"\n===== {case.id}: {case.question}")
    start = time.perf_counter()
    try:
        query = understand(case.question, case.history)
        record.query = query.text
        record.input_tokens, record.output_tokens = query.input_tokens, query.output_tokens
        choice = choose_sources(query.text)
        record.sources, record.source_choice = choice.groups, choice.result
        record.input_tokens += choice.input_tokens
        record.output_tokens += choice.output_tokens
        print(f"검색한 글: {query.text}\n고른 출처: {', '.join(choice.groups) or choice.result}\n검색된 문서:")
        # 혜택과 무관한 말에 억지로 찾은 문서를 붙이면 비용만 들고 답에 섞일 수 있다
        hits = mentioned(case.question, case.history, case.today) or ([] if choice.result is ChoiceResult.NONE else search(query.text, choice.groups, case.today, choice.wide, choice.keywords, told_before(case)))
        chosen = shortlist(case, hits, verdicts=[])
        hits = chosen.hits
        record.retrieved = [h.doc_id for h in hits]
        for n, hit in enumerate(hits, start=1):
            print(f"  {n}. {hit.title} ({hit.doc_id})")
        # 평가는 Spring 없이 돌려서 자격 판정을 비워 둔다
        result = answer(case, hits, [], chosen)
        record.answer = result.text
        record.cited = [h.doc_id for h in result.cited]
        record.input_tokens += result.input_tokens
        record.output_tokens += result.output_tokens
        print(f"\n{result.text}\n\n출처:")
        for hit in result.cited:
            print(f"  - {hit.title}: {hit.url or '링크 없음'}")
    except Exception as e:
        # 종류를 가리지 않는 이유: 한 문항이 어떤 이유로 실패해도 나머지는 계속하고, 이유는 기록에 남긴다
        record.error = f"{type(e).__name__}: {e}"
        print(f"실패: {record.error}", file=sys.stderr)
    record.latency_ms = round((time.perf_counter() - start) * 1000)
    return record


def load_cases(ids: list[str]) -> list[EvalCase]:
    """ids가 비어 있으면 전체"""
    with EVAL_PATH.open(encoding="utf-8") as f:
        cases = [EvalCase.model_validate_json(line) for line in f]
    missing = set(ids) - {c.id for c in cases}
    if missing:
        raise SystemExit(f"{EVAL_PATH.name}에 없는 id예요: {', '.join(sorted(missing))}")
    return [c for c in cases if not ids or c.id in ids]


def run_eval(cases: list[EvalCase]) -> bool:
    # 모델을 먼저 불러온다: 첫 문항의 latency에 섞이지 않고, 불러오지 못하면 문항을 돌리기 전에 끝난다
    search(cases[0].question, [], cases[0].today)
    RUNS_DIR.mkdir(exist_ok=True)
    path = RUNS_DIR / f"{datetime.now():%Y%m%d_%H%M%S}.jsonl"
    ok = True
    with path.open("x", encoding="utf-8") as f:
        for case in cases:
            record = run_case(case)
            ok = ok and record.error is None
            f.write(record.model_dump_json() + "\n")
            f.flush()   # 중간에 멈춰도 끝난 문항은 남게
    print(f"\n저장: {path}")
    return ok


def main() -> None:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--question")
    mode.add_argument("--ids", nargs="+")
    mode.add_argument("--all", action="store_true")
    parser.add_argument("--today", type=date.fromisoformat, help="기준 날짜 (--question에 필요)")
    parser.add_argument("--profile", type=Profile.model_validate_json, default=Profile(), help="ProfileDto 모양의 JSON")
    args = parser.parse_args()

    if args.question:
        if not args.today:
            parser.error("--question에는 --today가 필요해요 (예: --today 2026-12-23)")
        ok = run_case(EvalCase(id=SINGLE_ID, question=args.question, profile=args.profile, today=args.today)).error is None
    else:
        ok = run_eval(load_cases(args.ids or []))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
