"""데이터 검토 화면. 행마다 유지·가리기·제외를 고르거나 값을 고치면 data/review/decisions.json 에 저장되고,
'반영하기'를 누르면 build_clean → profile_report 를 다시 돌려 data/clean·DuckDB 에 반영한다.

실행: .venv/bin/python -m uvicorn review_app:app --app-dir analysis --port 8100
"""
import html, json, re, threading
from pathlib import Path
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

import build_clean as bc
import profile_report as pr
import preprocess as pp
import preprocess2 as pp2

app = FastAPI()
UI = Path(__file__).with_name("review_ui.html")
CONTACT = bc.PHONE.pattern + r"|[\w.+-]+@[\w-]+\.[\w.-]+"  # 이메일은 묶음 없이 (str.contains 경고 방지)
_lock = threading.Lock()
_cache: dict = {}


KINDS = [  # (형태, 값 패턴) — 위에서부터 먼저 맞는 것
    ("bool", r"[YN]"),
    ("date", r"(19|20)\d{2}(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])|(19|20)\d{2}[-.](0?[1-9]|1[0-2])[-.](0?[1-9]|[12]\d|3[01])\.?"),
    ("datetime", r"(19|20)\d{2}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2})?(\.\d+)?"),
    ("기간", r"\d{8} ?~ ?\d{8}"),
    ("코드", r"0\d+(,0\d+)*"),          # 앞자리 0이 있는 숫자 = 번호표(코드), 계산용 숫자 아님
    ("코드 목록", r"\d+(,\d+)+"),
    ("int", r"-?\d+"),
    ("float", r"-?\d+\.\d+"),
    ("url", r"https?://\S+"),
]


ID_NAME = re.compile(r"(No|Cd|Id|ID|Sn|SN|Key|key|id)$")


def kind_of(s):
    """칸의 실제 값 형태. 값이 95% 이상 한 패턴에 맞으면 그 형태, 아니면 str/text."""
    if pd.api.types.is_bool_dtype(s): return "bool"
    if pd.api.types.is_integer_dtype(s): return "int"
    if pd.api.types.is_float_dtype(s): return "float"
    if pd.api.types.is_datetime64_any_dtype(s): return "datetime"
    v = s.dropna().astype(str).str.strip()
    v = v[v != ""]
    if v.empty: return "빈 칸"
    k = next((k for k, pat in KINDS if v.str.fullmatch(pat).mean() >= 0.95), None)
    if k is None and v.str.fullmatch(r"\d+(,\d+)*").mean() >= 0.9:
        k = "int"  # 숫자 칸인데 일부 값만 어긋남 (아래 ID 판정으로 넘김)
    if k in ("int", "코드 목록") and ID_NAME.search(str(s.name)):
        return "ID" if k == "int" else "코드 목록"  # 이름이 번호·코드인 숫자 = 계산하지 않는 식별자
    return k or ("text" if v.str.len().mean() > 80 else "str")


assert [kind_of(pd.Series(x)) for x in (["Y", "N"], ["20260401"], ["0054002", "0042006"], ["0013003,0013001"], ["16", "3"],
        ["2026-12-04 10:30:15"], ["20260119 ~ 20260209"], ["https://a.kr"], ["보조금"], [None])] + [kind_of(pd.Series(["2026120400540"], name="plcyNo"))] == \
    ["bool", "date", "코드", "코드", "int", "datetime", "기간", "url", "str", "빈 칸", "ID"]


LABELS = json.loads(Path(__file__).with_name("column_labels.json").read_text(encoding="utf-8"))


def label_of(name, col):
    """칸 한글 설명. 크롤링 칸은 이미 한글이라 공통 칸·'목록.' 조각만 설명."""
    if name.startswith("final_"):
        return FINAL_LABELS.get((name.removeprefix("final_"), col), "")
    name = base(name)
    extra = {"check_needed": "확인 필요 (조건이 '기타'로만 있는 칸 이름, 2차 확인 이유)", "상시": "상시 (먼 날짜·0·날짜 아닌 값 / 2차: 온통청년은 신청기간 상시 코드, 마이홈·채용은 공고 이름의 '상시'도 포함)"}
    if col in extra:
        return extra[col]
    if col.endswith("Nm") and (col[:-2] in pp2.CODES or col == "zipCdNm"):  # 2차가 만든 코드→한글 칸: jobCdNm ← jobCd
        code = LABELS.get(name, {}).get(col[:-2], "")
        return code.split(" 코드")[0] + " (코드를 한글로)"
    for suf, word in (("_start", " 시작일"), ("_end", " 마감일")):
        if col.endswith(suf):
            return (label_of(name, col.removesuffix(suf)) or col.removesuffix(suf)) + word
    if name.startswith("crawl_"):
        common = LABELS["_크롤링 공통"]
        return common.get(col) or (common["목록."] if col.startswith("목록.") else "")
    return LABELS.get(name, {}).get(col, "")


FINAL_LABELS = {(t, c): d.replace("''", "'") for t, c, d in re.findall(  # 최종(DB) 칸 설명은 schema.sql 의 COMMENT
    r"COMMENT ON COLUMN (\w+)\.(\w+) IS '((?:[^']|'')*)'", Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))}


def prep_frames():
    """1차·2차 전처리 결과(data/prep, data/prep2)와 DB에 넣는 최종 모양(data/final). 목록 칸은 화면용 JSON 글자로."""
    out = {}
    final = sorted((bc.ROOT / "data" / "final").glob("*.parquet"))
    for tag, f in [("prep", f) for f in sorted(pp.PREP.glob("*.parquet"))] + [("prep2", f) for f in sorted(pp2.PREP2.glob("*.parquet"))] + [("final", f) for f in final]:
        df = pd.read_parquet(f)
        for c in df.select_dtypes("bool").columns:  # 칸 요약(profile_col)이 참/거짓 칸을 못 다뤄서 Y/N 글자로
            df[c] = df[c].map({True: "Y", False: "N"})
        for c in df.columns:
            if df[c].map(lambda v: hasattr(v, "__len__") and not isinstance(v, str)).any():
                df[c] = df[c].map(lambda v: json.dumps(list(v), ensure_ascii=False) if hasattr(v, "__len__") and not isinstance(v, str) else v)
        out[f"{tag}_{f.stem}"] = df
    return out


_build = threading.Lock()


def frames():
    with _build:  # 첫 요청 여러 개가 동시에 오면 덜 채워진 목록을 돌려주지 않게
        if not _cache:
            _cache.update(build_frames())
    return _cache


def build_frames():
    out = {}
    for name, df in {**bc.load_all(), **prep_frames()}.items():
        text = df.drop(columns="_key").astype("string").fillna("")  # pandas 3은 astype(str)가 빈칸을 그대로 둠
        flagged = text.apply(lambda s: s.str.contains(CONTACT, regex=True, na=False)).any(axis=1)
        out[name] = {"df": df, "flagged": flagged, "kinds": {c: kind_of(df[c]) for c in df.columns.drop("_key")},
                     "labels": {c: label_of(name, c) for c in df.columns.drop("_key")}, "search": text.agg(" ".join, axis=1).str.lower()}
    return out


def get(name):
    f = frames().get(name)
    if f is None:
        raise HTTPException(404, "없는 출처")
    return f


def decisions():
    return bc.load_decisions()


def base(name):
    """전처리 결과(prep_x, prep2_x)의 검토 결정은 원본 x 에 저장해요. 행 키가 같아요."""
    return re.sub(r"^prep2?_", "", name)


def save_decisions(d):
    bc.DECISIONS.parent.mkdir(parents=True, exist_ok=True)
    tmp = bc.DECISIONS.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(bc.DECISIONS)  # 쓰다가 끊겨도 기존 파일이 깨지지 않게


def contacts_in(r):
    """행 안의 휴대폰·이메일 (목록 화면에 보여줄 용도)."""
    vals = [v for v in r.drop("_key") if isinstance(v, str)]
    return sorted({m.group(0) for v in vals for m in re.finditer(CONTACT, v)})


def jsonable(v):
    return None if v is None or (isinstance(v, float) and pd.isna(v)) or v is pd.NA else (v if isinstance(v, (int, float, bool)) else str(v))


@app.get("/")
def index():
    return FileResponse(UI)


@app.get("/api/sources")
def sources():
    dec = decisions()
    return [{"name": n, "rows": len(f["df"]), "cols": f["df"].shape[1] - 1, "flagged": int(f["flagged"].sum()),
             "reviewed": int(f["df"]["_key"].isin(dec.get(base(n), {})).sum())} for n, f in frames().items()]


@app.get("/api/sources/{name}/columns")
def columns(name: str):
    df = get(name)["df"].drop(columns="_key")
    out = []
    for c in df.columns:
        p = pr.profile_col(df[c])
        out.append({"col": c, "missing": p["결측·빈값"], "unique": int(p["고유값"]),
                    "dist": html.unescape(str(p.get("분포", ""))), "flags": p["이상 신호"]})
    return out


@app.get("/api/sources/{name}/rows")
def rows(name: str, q: str = "", flagged: bool = False, status: str = "", sort: str = "", desc: bool = False, page: int = 1, size: int = 30):
    f, dec = get(name), decisions().get(base(name), {})
    keep = pd.Series(True, index=f["df"].index)
    if flagged:
        keep &= f["flagged"]
    if q:
        keep &= f["search"].str.contains(q.lower(), regex=False)
    acts = f["df"]["_key"].map(lambda k: (dec.get(k) or {}).get("action") or ("edit" if (dec.get(k) or {}).get("edits") else ""))
    if status:
        keep &= acts == ("" if status == "none" else status)
    df = f["df"][keep]
    if sort == "_status":  # 미검토 → 유지 → 가리기 → 제외 → 수정만
        by = acts[keep].map({"": 0, "keep": 1, "mask": 2, "drop": 3, "edit": 4})
    elif sort in df.columns:
        by = df[sort]
        num = pd.to_numeric(by, errors="coerce")
        if num.notna().sum() == by.notna().sum():  # 숫자만 든 글자 칸은 숫자로 비교 (998400 < 1000000)
            by = num
    else:
        by = None
    if by is not None:  # 같은 값끼리는 원래 순서, 빈 칸은 늘 맨 뒤
        try:
            idx = by.sort_values(ascending=not desc, kind="stable", na_position="last").index
        except TypeError:  # 숫자·글자가 섞인 칸은 글자로 비교
            idx = by.astype("string").sort_values(ascending=not desc, kind="stable", na_position="last").index
        df = df.loc[idx]
    part = df.iloc[(page - 1) * size: page * size]
    return {"total": len(df), "columns": list(df.columns.drop("_key")), "kinds": f["kinds"], "labels": f["labels"], "contact": CONTACT,
            "rows": [{"key": r["_key"], "decision": dec.get(r["_key"]),
                      "contacts": contacts_in(r),
                      "values": {c: (None if (v := jsonable(r[c])) is None else str(v)[:160]) for c in df.columns.drop("_key")}}
                     for _, r in part.iterrows()]}


@app.get("/api/sources/{name}/row")
def row(name: str, key: str):
    df = get(name)["df"]
    hit = df[df["_key"] == key]
    if hit.empty:
        raise HTTPException(404, "없는 행")
    r = hit.iloc[0]
    return {"key": key, "decision": decisions().get(base(name), {}).get(key),
            "values": {c: jsonable(r[c]) for c in df.columns.drop("_key")}, "kinds": get(name)["kinds"], "labels": get(name)["labels"], "contact": CONTACT}


class Decision(BaseModel):
    key: str
    action: str | None = None  # keep | mask | drop | None(결정 취소)
    edits: dict[str, str] | None = None


@app.post("/api/sources/{name}/decision")
def decide(name: str, d: Decision):
    name = base(name)  # 전처리 화면에서 눌러도 원본 결정으로 저장
    if d.action not in (None, "keep", "mask", "drop"):
        raise HTTPException(400, "action은 keep·mask·drop 중 하나")
    df = get(name)["df"]
    if not (df["_key"] == d.key).any():
        raise HTTPException(404, "없는 행")
    bad = set(d.edits or {}) - set(df.columns.drop("_key"))
    if bad:
        raise HTTPException(400, f"없는 칸: {sorted(bad)}")
    with _lock:
        all_dec = decisions()
        cur = all_dec.setdefault(name, {})
        entry = {"action": d.action, "edits": d.edits or None}
        entry = {k: v for k, v in entry.items() if v}
        if entry:
            cur[d.key] = entry
        else:
            cur.pop(d.key, None)
        if not cur:
            all_dec.pop(name, None)
        save_decisions(all_dec)
    return {"ok": True, "decision": entry or None}


@app.post("/api/apply")
def apply():
    with _lock:
        bc.main()
        pp.main()
        pp2.main()
        pr.main()
        _cache.clear()  # 전처리 결과를 다시 읽게
    return {"ok": True, "sources": {n: len(pd.read_parquet(bc.CLEAN / f"{n}.parquet")) for n in frames() if n == base(n)}}
