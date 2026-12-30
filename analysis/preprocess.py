"""1차 전처리: 검토 반영된 표(build_clean과 같은 입력) → data/prep/<출처>.parquet
규칙 (팀 정의, 이것만 한다)
  1. 마이홈·채용은 서울 외도 유지. 나머지 지역 정보가 있는 출처는 서울(+전국) 대상만 남김
  2. "" - . 없음 해당없음 별도 문의 → null
  3. 제한없음 무관 학력무관 (및 그 뜻의 코드) → null (= 조건 없음)
  4. 조건이 '기타'로만 있으면 check_needed 에 그 칸 이름 기록
  5. 날짜 → YYYY-MM-DD, 기간 글자 → <칸>_start / <칸>_end
  6. 20501231 같은 먼 날짜·0·날짜 아닌 값 → null + 상시
  7. www. 로 시작하는 링크 → https:// 붙임
  8. 쉼표 목록 → list

사용: .venv/bin/python analysis/preprocess.py
"""
import io, json, re
from contextlib import redirect_stdout
from pathlib import Path
import pandas as pd
import build_clean as bc

PREP = bc.ROOT / "data" / "prep"

NULLS = {"", "-", ".", "없음", "해당없음", "해당 없음", "별도 문의", "별도문의"}
NO_LIMIT = {"제한없음", "제한 없음", "무관", "학력무관",
            "0013010", "0049010", "0011009", "0014010", "0055003", "0043001", "R7010"}  # 공식 코드표상 제한없음·무관
OTHER = {"기타", "0013009", "0049009", "0011008", "0014009", "0043003"}  # 조건 '기타' = 글로만 있음

# 출처별 칸 지정 (값 모양만 보고 고르면 본문 속 쉼표·날짜까지 건드리게 돼서 직접 적는다)
LISTS = {
    "youthcenter_policy": ["zipCd", "plcyKywdNm", "lclsfNm", "mclsfNm", "jobCd", "schoolCd", "plcyMajorCd", "sbizCd"],
    "public_recruit": ["ncsCdLst", "ncsCdNmLst", "hireTypeLst", "hireTypeNmLst", "workRgnLst", "workRgnNmLst", "acbgCondLst", "acbgCondNmLst"],
    "work24_training": ["certificate"],
    "crawl_support_info": ["대상"],
    "crawl_research": ["키워드", "목록.키워드"],
}
JSON_LISTS = ["링크", "첨부파일"]  # 크롤링에서 이미 JSON 목록 글자로 저장된 칸
DATES = {
    "youthcenter_policy": ["bizPrdBgngYmd", "bizPrdEndYmd", "frstRegDt", "lastMdfcnDt"],
    "public_recruit": ["pbancBgngYmd", "pbancEndYmd"],
    "myhome_rent": ["rcritPblancDe", "przwnerPresnatnDe", "beginDe", "endDe"],
    "myhome_sale": ["rcritPblancDe", "przwnerPresnatnDe", "beginDe", "endDe"],
    "seoul_culture": ["RGSTDATE", "STRTDATE", "END_DATE"],
    "work24_training": ["traStartDate", "traEndDate"],
    "crawl_notice": ["등록일", "목록.등록일"],
}
RANGES = {
    "youthcenter_policy": ["aplyYmd"],
    "seoul_culture": ["DATE"],
    "crawl_support_info": ["신청기간"],
    "crawl_central_policy": ["사업개요.사업신청기간"],
    "crawl_seoul_policy": ["사업개요.사업신청기간"],
    "crawl_gu_policy": ["사업개요.사업신청기간"],
}
CONDS = {  # 규칙 4를 볼 조건 칸
    "youthcenter_policy": ["jobCd", "schoolCd", "plcyMajorCd", "sbizCd", "earnCndSeCd"],
    "crawl_support_info": ["대상"],
    **{s: ["신청자격.학력", "신청자격.전공요건", "신청자격.취업상태", "신청자격.특화분야 요건"]
       for s in ("crawl_central_policy", "crawl_seoul_policy", "crawl_gu_policy")},
}
SEOUL = {  # 규칙 1: 행 → 서울(또는 전국 포함) 대상인지
    "youthcenter_policy": lambda r: any(str(z).startswith("11") for z in (r["zipCd"] if isinstance(r["zipCd"], list) else [])),
    "work24_training": lambda r: str(r["address"] or "").startswith("서울"),
    "crawl_space": lambda r: str(r["위치"] or "").startswith("서울"),
}
OTHER_METRO = (  # 전국으로 잘못 적힌 타 지자체 정책을 걸러낼 광역지자체 정식 명칭
    "부산광역시", "대구광역시", "인천광역시", "광주광역시", "대전광역시", "울산광역시", "세종특별자치시",
    "경기도", "강원특별자치도", "강원도", "충청북도", "충청남도",
    "전북특별자치도", "전라북도", "전라남도", "전남광주통합특별시", "경상북도", "경상남도", "제주특별자치도",
)
OPEN_TEXT_COLS = ("plcyNm", "plcyExplnCn", "plcySprtCn", "plcyAplyMthdCn", "addAplyQlfcCndCn", "ptcpPrpTrgtCn", "etcMttrCn")
OPEN_OTHER = re.compile(
    r"전국|수도권|워케이션|(?<!기)타\s*(?:지역|시\s*[·ㆍ.]?\s*[도군])|(?<![해제과])외지|(?<![제해])외\s*(?:지역\S*\s*)?거주|살아\s*보기|귀농|귀촌|귀환"
)

DATE_RE = re.compile(r"((?:19|20|99)\d{2})[-.\s]*(\d{1,2})[-.\s]*(\d{1,2})")


def clean_str(v):
    """규칙 2·3·7 (글자 하나)."""
    if not isinstance(v, str):
        return v
    s = v.strip()
    if s in NULLS or s in NO_LIMIT:
        return None
    return "https://" + s if s.startswith("www.") else s


def to_date(v):
    """규칙 5·6. (날짜 또는 None, 상시 여부)"""
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None, False
    m = DATE_RE.search(str(v))
    if not m:
        return None, str(v).strip() != ""  # 0·'상시' 등 날짜 아닌 값
    y, mo, d = map(int, m.groups())
    if y >= 2050:
        return None, True
    try:
        return pd.Timestamp(y, mo, d).strftime("%Y-%m-%d"), False
    except ValueError:
        return None, True


def split_range(v):
    """'20260101 ~ 20261231' / '2026-12-08 ~ 2026-12-14 00 : 00' → (시작, 끝, 상시)"""
    if not isinstance(v, str) or not v.strip():
        return None, None, False
    parts = v.split("~", 1)
    (a, sa), (b, sb) = to_date(parts[0] if parts[0].strip() else None), to_date(parts[1] if len(parts) > 1 else None)
    always = "상시" in v or sb or (sa and not b)
    return a, b, bool(always)


def to_list(v, sep=","):
    if not isinstance(v, str):
        return v
    items = [x for x in (clean_str(p) for p in v.split(sep)) if x]
    return items or None


def _str(v):
    return v if isinstance(v, str) else ""


def is_wrong_region(r):
    """전국(10개 시도 이상)으로 적혔지만 타 광역지자체 주관이고 타지역 개방 표현이 없는 정책인가."""
    zips = r.get("zipCd") if isinstance(r.get("zipCd"), list) else []
    if len({str(z)[:2] for z in zips if len(str(z)) >= 2}) < 10:
        return False
    org = _str(r.get("sprvsnInstCdNm"))
    if not any(m in org for m in OTHER_METRO):
        return False
    return not OPEN_OTHER.search(" ".join(_str(r.get(c)) for c in OPEN_TEXT_COLS))


def prep(name, df):
    df = df.copy()
    always = pd.Series(False, index=df.index)
    for c in df.columns.drop("_key"):
        if df[c].dtype == object or pd.api.types.is_string_dtype(df[c]):
            df[c] = df[c].astype(object).map(clean_str)
    for c in LISTS.get(name, []):
        if c in df:
            df[c] = df[c].map(to_list)
    for c in JSON_LISTS:
        if c in df:
            df[c] = df[c].map(lambda v: [x for x in (clean_str(i) for i in json.loads(v)) if x] or None if isinstance(v, str) and v.startswith("[") else v)
    for c in DATES.get(name, []):
        if c in df:
            r = df[c].map(to_date)
            df[c], always = r.str[0], always | r.str[1]
    for c in RANGES.get(name, []):
        if c in df:
            r = df[c].map(split_range)
            i = df.columns.get_loc(c)
            df.insert(i + 1, f"{c}_start", r.str[0])
            df.insert(i + 2, f"{c}_end", r.str[1])
            always |= r.str[2]
            df = df.drop(columns=c)
    conds = [c for c in CONDS.get(name, []) if c in df]
    if conds:
        def other(r):
            hit = [c for c in conds if any(x in OTHER for x in (r[c] if isinstance(r[c], list) else [r[c]]))]
            return hit or None
        df["check_needed"] = df.apply(other, axis=1)
    for c in LISTS.get(name, []) + conds:  # 규칙 3: 목록 안의 제한없음 코드 제거
        if c in df:
            df[c] = df[c].map(lambda v: ([x for x in v if x not in NO_LIMIT] or None) if isinstance(v, list) else v)
    if (DATES.get(name) or RANGES.get(name)):
        df["상시"] = always
    if name in SEOUL:
        df = df[df.apply(SEOUL[name], axis=1)]
    if name == "youthcenter_policy" and len(df):
        drop = df.apply(is_wrong_region, axis=1)
        if drop.any():
            removed = df[drop]
            print(f"[youthcenter_policy] 타 지자체 오기재 {len(removed)}건 제외")
            for _, row in removed.iterrows():
                print(f"  - {_str(row.get('plcyNm'))} ({_str(row.get('sprvsnInstCdNm'))})")
            df = df[~drop]
    return df.reset_index(drop=True)


# 규칙 자가 점검
assert clean_str(" 해당없음 ") is None and clean_str("학력무관") is None and clean_str("www.a.kr") == "https://www.a.kr"
assert to_date("20260301") == ("2026-03-01", False) and to_date("2026.12.15") == ("2026-12-15", False)
assert to_date("2027-02-12 00:00:00.0") == ("2027-02-12", False) and to_date("20501231") == (None, True) and to_date("0") == (None, True)
assert split_range("20260119 ~ 20260209") == ("2026-01-19", "2026-02-09", False)
assert split_range("2026-12-08 ~ 2026-12-14\n 00 : 00") == ("2026-12-08", "2026-12-14", False)
assert split_range("상시  [ 선착순 마감 ]") == (None, None, True) and split_range("20260101 ~ 20501231") == ("2026-01-01", None, True)
assert to_list("0013003, 0013010,해당없음") == ["0013003"]  # 제한없음 코드·null 값은 목록에서 빠짐
_t = prep("youthcenter_policy", pd.DataFrame({"_key": ["a", "b"], "zipCd": ["11110,26110", "26110"], "jobCd": ["0013009", "0013010"],
          "aplyYmd": ["20260101 ~ 20261231", ""], "etcMttrCn": ["-", "www.x.kr"]}))
assert len(_t) == 1 and _t.loc[0, "check_needed"] == ["jobCd"] and _t.loc[0, "zipCd"] == ["11110", "26110"] and pd.isna(_t.loc[0, "etcMttrCn"])
_z10 = ",".join(f"{p}110" for p in ("11", "26", "27", "28", "29", "30", "31", "36", "41", "43"))
_z9 = ",".join(f"{p}110" for p in ("11", "26", "27", "28", "29", "30", "31", "36", "41"))
_buf = io.StringIO()
with redirect_stdout(_buf):
    _r = prep("youthcenter_policy", pd.DataFrame({
        "_key": ["drop", "z9", "open_nat", "open_etc", "open_out", "sejong_hall", "korail", "title_only", "nan_row"],
        "zipCd": [_z10, _z9, _z10, _z10, _z10, _z10, _z10, _z10, _z10],
        "sprvsnInstCdNm": ["전라남도", "전라남도", "경상북도 의성군", "전남광주통합특별시", "세종특별자치시", "세종문화회관", "한국철도공사", "교육부", None],
        "plcyNm": ["전남 청년수당", "9개시도 정책", "귀촌 지원", "한달 살아보기", "청년 정착", "문화패스", "철도할인", "경기도 장학금", None],
        "plcyExplnCn": ["도민 대상", "도민 대상", None, None, "세종 외 거주 청년 가능", None, None, "장학금", float("nan")],
    }))
assert _r["_key"].tolist() == ["z9", "open_nat", "open_etc", "open_out", "sejong_hall", "korail", "title_only", "nan_row"]
assert "1건 제외" in _buf.getvalue() and "전남 청년수당" in _buf.getvalue() and "전라남도" in _buf.getvalue()
for _txt in ("수도권 청년", "충남 워케이션", "경북 외 지역에 거주", "타 시·도", "타시군"):
    assert not is_wrong_region({"zipCd": _z10.split(","), "sprvsnInstCdNm": "충청남도", "plcyExplnCn": _txt})
for _txt in ("기타 지역", "해외지원", "제외지역"):
    assert is_wrong_region({"zipCd": _z10.split(","), "sprvsnInstCdNm": "충청남도", "plcyExplnCn": _txt})


def main():
    PREP.mkdir(parents=True, exist_ok=True)
    dec = bc.load_decisions()
    for name, df in bc.load_all().items():
        out = prep(name, bc.apply_decisions(df, dec.get(name, {})))
        out.to_parquet(PREP / f"{name}.parquet", index=False)
        print(f"{name:24s} {len(df):6d}행 → {len(out):6d}행")


if __name__ == "__main__":
    main()
