"""data/raw(API 원본) + data/*.jsonl(크롤링) → 표 형태로 정리 → 검토 결과 반영 → data/clean/<출처>.parquet
S3 clean 영역과 같은 구조. raw는 그대로 두고 clean만 다시 만들 수 있다.
검토 결과는 data/review/decisions.json (검토 화면 analysis/review_app.py 에서 저장)

사용: .venv/bin/python analysis/build_clean.py
"""
import json, re
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW, CLEAN = ROOT / "data" / "raw", ROOT / "data" / "clean"
DECISIONS = ROOT / "data" / "review" / "decisions.json"

# 응답에서 레코드 목록을 꺼내는 방법 (출처별 응답 모양이 다 다름)
EXTRACT = {
    "youthcenter_policy": lambda d: d["result"]["youthPolicyList"],
    "kstartup": lambda d: d["data"],
    "myhome_rent": lambda d: d["response"]["body"]["item"],
    "myhome_sale": lambda d: d["response"]["body"]["item"],
    "work24_training": lambda d: d["srchList"],
    "public_recruit": lambda d: d["result"],
    "seoul_culture": lambda d: d["culturalEventInfo"]["row"],
}

# 행을 하나로 가리키는 칸 (검토 결과를 행에 붙이는 열쇠). 크롤링은 모두 id
KEY_COLS = {
    "youthcenter_policy": ["plcyNo"],
    "public_recruit": ["recrutPblntSn"],
    "myhome_rent": ["pblancId", "houseSn", "brtcNm", "signguNm", "sumSuplyCo"],  # 전세임대·집주인임대는 같은 단지 번호로 지역·호수별 행이 나뉨
    "myhome_sale": ["pblancId", "houseSn"],
    "work24_training": ["trprId", "trprDegr"],
    "seoul_culture": ["TITLE", "DATE", "PLACE"],
}

# 원문 HTML은 본문 텍스트와 중복이라 뺀다. 문의 번호·담당자는 지원자에게 필요한 정보라 기본은 그대로 둔다
DROP_COLS = {"본문_html"}

PHONE = re.compile(r"(?<!\d)01[016789][-.\s)]?\d{3,4}[-.\s]?\d{4}(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@([\w-]+\.[\w.-]+)")


def mask(v):
    """검토에서 '가리기'로 고른 행에만 쓴다."""
    if not isinstance(v, str):
        return v
    return EMAIL.sub(r"***@\1", PHONE.sub("010-****-****", v))


assert mask("문의 010-1234-5678, a.b@x.go.kr / 02-120") == "문의 010-****-****, ***@x.go.kr / 02-120"
assert mask("20261111005400114829") == "20261111005400114829"  # 긴 번호 안은 건드리지 않음


def load_raw(src):
    rows = []
    days = sorted((RAW / src).glob("dt=*"))
    for f in sorted(days[-1].glob("page_*")) if days else []:  # 가장 최근 수집본만 (섞으면 바뀐 내용 대신 옛 내용이 남음)
        rows += EXTRACT[src](json.loads(f.read_text(encoding="utf-8")))
    return rows


def to_frame(name, rows):
    df = pd.json_normalize(rows, max_level=1)
    df = df.drop(columns=[c for c in df.columns if c in DROP_COLS], errors="ignore")
    for c in df.columns:  # 리스트·딕셔너리 칸은 JSON 문자열로 (parquet 저장용)
        if df[c].map(lambda v: isinstance(v, (list, dict))).any():
            df[c] = df[c].map(lambda v: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v)
        if df[c].map(lambda v: isinstance(v, (int, float))).any():  # 숫자 칸에 섞인 빈 글자는 빈 값으로 (섞이면 parquet 저장이 멈춤)
            df[c] = df[c].replace("", None)
    df = df.drop_duplicates()
    cols = [c for c in KEY_COLS.get(name, ["id"]) if c in df.columns]
    # shortcut: 열쇠 칸이 없는 출처는 순번을 열쇠로 쓴다(원본 순서가 바뀌면 검토 결과가 어긋남) → 생기면 KEY_COLS에 추가
    df.insert(0, "_key", df[cols].astype(str).agg("|".join, axis=1) if cols else df.index.astype(str))
    return df.drop_duplicates("_key").reset_index(drop=True)


def load_all():
    """출처 이름 → 검토 전 표."""
    # EXTRACT에 없는 raw 폴더(예: 교체된 lh_notice)는 원본만 남기고 읽지 않는다
    sources = {p.name: lambda n=p.name: load_raw(n) for p in RAW.iterdir() if p.is_dir() and p.name in EXTRACT}
    for f in (ROOT / "data").glob("*.jsonl"):  # 크롤링 데이터
        sources[f"crawl_{f.stem}"] = lambda f=f: [json.loads(l) for l in f.open(encoding="utf-8")]
    return {name: to_frame(name, load()) for name, load in sorted(sources.items())}


def load_decisions():
    return json.loads(DECISIONS.read_text(encoding="utf-8")) if DECISIONS.exists() else {}


def apply_decisions(df, dec):
    """dec = {행열쇠: {"action": "keep"|"mask"|"drop", "edits": {칸: 값}}}"""
    if not dec:
        return df
    df = df.copy()
    for key, d in dec.items():
        hit = df["_key"] == key
        if d.get("action") == "mask":
            for c in df.columns.drop("_key"):
                new = df.loc[hit, c].map(mask)
                if not new.equals(df.loc[hit, c]):  # 실제로 바뀐 칸만 (빈칸 섞인 글자 칸에 넣다가 타입 오류 나는 것 방지)
                    df[c] = df[c].astype(object)
                    df.loc[hit, c] = new
        for c, v in (d.get("edits") or {}).items():
            if c in df.columns:
                df[c] = df[c].astype("string")  # 화면에서 고친 값은 글자라서, 숫자 칸이어도 글자 칸으로 맞춘다
                df.loc[hit, c] = v
    drop = [k for k, d in dec.items() if d.get("action") == "drop"]
    return df[~df["_key"].isin(drop)]


_t = apply_decisions(pd.DataFrame({"_key": ["a", "b", "c"], "t": ["010-1234-5678", "x", None], "n": [1, 2, 3]}),
                     {"a": {"action": "mask"}, "b": {"action": "drop"}, "c": {"edits": {"n": "9"}}})
assert list(_t["_key"]) == ["a", "c"] and _t.iloc[0]["t"] == "010-****-****" and _t.iloc[1]["n"] == "9"


def main():
    CLEAN.mkdir(parents=True, exist_ok=True)
    decisions = load_decisions()
    for name, df in load_all().items():
        out = apply_decisions(df, decisions.get(name, {}))
        out.to_parquet(CLEAN / f"{name}.parquet", index=False)
        print(f"{name:24s} {len(df):6d}건 → 검토 반영 후 {len(out):6d}건, 칸 {out.shape[1] - 1}개")


if __name__ == "__main__":
    main()
