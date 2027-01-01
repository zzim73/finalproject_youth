"""API 수집 → 정제 → 1차 → 2차 전처리 → DB에 넣을 최종 모양까지 한 번에. 결과는 data/prep2, data/final (DB 적재는 load.py)

사용: .venv/bin/python analysis/pipeline.py
"""
import sys
import build_clean, collect, load, preprocess, preprocess2

def run(do_collect: bool = True) -> list[str]:
    """API 수집(생략 가능) → 정제 → 1차 → 2차 전처리. 받기에 실패한 출처 이름 목록을 돌려준다."""
    failed = collect.collect(preprocess2.STEPS) if do_collect else []  # 서비스에 쓰는 API 5개(출처 6개)만
    for step in (build_clean, preprocess, preprocess2):
        step.main()
    return failed


if __name__ == "__main__":
    failed = run()
    load.export()
    if failed:
        sys.exit(f"수집 실패, 지난 수집본으로 처리함: {failed}")
