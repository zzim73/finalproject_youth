"""data/prep2 → PostgreSQL. 표 구조는 schema.sql(ERD) 그대로.
  - 처음 돌리면 schema.sql로 표 21개를 만든다 (item 표가 이미 있으면 건너뜀)
  - 공고마다 item(공통 목록)에 한 줄, 출처별 상세 표에 한 줄. 둘은 item_id로 이어진다
  - 상세 표 칸 이름은 API 이름을 snake_case로 (plcyNm → plcy_nm)
  - 정책에는 보조금24에서 사람이 공고를 확인하고 고른 것(data/gov24_policy.csv)도 같이 넣는다
  - 온통청년에 적힌 신청 기간이 공고와 다르면 확인한 날짜(data/policy_dates.csv)로 바꿔 넣는다
  - 다시 돌리면 바뀐 행은 고치고, 이번 수집에 없는 공고는 지우지 않고 item.is_active = false (단, 정책은 끄지 않고 그대로 두며 볼 때 날짜로 상태를 정한다)

사용: .env 에 DATABASE_URL 을 넣고 .venv/bin/python analysis/load.py
     DB 없이 넣을 모양만 파일로: .venv/bin/python analysis/load.py --export  (→ data/final)
"""
import hashlib, json, os, re, sys
import pandas as pd
import build_clean as bc
import preprocess2 as pp2

HOUSE = """_key pblancId houseSn pblancNm sttusNm suplyInsttNm houseTyNm recruit_mode hsmpNm brtcNm signguNm fullAdres
    sumSuplyCo rcritPblancDe beginDe endDe przwnerPresnatnDe refrnc url pcUrl mobileUrl"""
TABLES = {  # 출처: (표 이름, 기본 키 칸, 넣을 칸)
    "youthcenter_policy": ("policy", ["plcyNo"], """plcyNo plcyNm plcyExplnCn lclsfNm mclsfNm plcyKywdNm sprvsnInstCdNm lastMdfcnDt
        plcySprtCn plcyPvsnMthdCdNm cashType sprtSclCnt
        aplyPrdSeCdNm aplyYmd_start aplyYmd_end plcyAplyMthdCn srngMthdCn sbmsnDcmntCn aplyUrlAddr refUrlAddr1 refUrlAddr2
        bizPrdBgngYmd bizPrdEndYmd bizPrdEtcCn
        sprtTrgtMinAge sprtTrgtMaxAge mrgSttsCdNm earnCndSeCdNm earnMinAmt earnMaxAmt earnEtcCn plcyMajorCdNm jobCdNm schoolCdNm
        sbizCdNm zipCdNm addAplyQlfcCndCn ptcpPrpTrgtCn etcMttrCn"""),
    "public_recruit": ("recruit", ["recrutPblntSn"], """recrutPblntSn recrutPbancTtl instNm pbancBgngYmd pbancEndYmd ncsCdNmLst
        hireTypeNmLst recrutSeNm workRgnNmLst acbgCondNmLst recrutNope replmprYn aplyQlfcCn disqlfcRsn prefCondCn prefCn
        scrnprcdrMthdExpln srcUrl"""),
    "work24_training": ("training", ["trprId", "trprDegr"], """trprId trprDegr title subTitle traStartDate traEndDate traMonths ncsLclsNm
        trainTarget wkendNm courseMan realMan yardMan address telNo certificate titleLink subTitleLink"""),
    "seoul_culture": ("culture_event", ["_key"], """_key TITLE CODENAME THEMECODE ORG_NAME GUNAME PLACE DATE_start DATE_end PRO_TIME
        USE_TRGT IS_FREE USE_FEE PROGRAM ETC_DESC INQUIRY LAT LOT MAIN_IMG HMPG_ADDR ORG_LINK"""),
    "myhome_rent": ("housing_rent", ["_key"], HOUSE + " suplyTyNm rentGtn_clean mtRntchrg_clean"),
    "myhome_sale": ("housing_sale", ["_key"], HOUSE + " enty prtpay surlus"),
}
TYPES = {c: t for t, cols in {
    "text[]": "lclsfNm mclsfNm plcyKywdNm plcyMajorCdNm jobCdNm schoolCdNm sbizCdNm zipCdNm ncsCdNmLst hireTypeNmLst workRgnNmLst acbgCondNmLst certificate",
    "date": """lastMdfcnDt aplyYmd_start aplyYmd_end bizPrdBgngYmd bizPrdEndYmd pbancBgngYmd pbancEndYmd traStartDate traEndDate
        DATE_start DATE_end rcritPblancDe beginDe endDe przwnerPresnatnDe""",
    "bigint": """sprtSclCnt sprtTrgtMinAge sprtTrgtMaxAge earnMinAmt earnMaxAmt recrutPblntSn recrutNope trprDegr courseMan realMan yardMan
        houseSn sumSuplyCo rentGtn_clean mtRntchrg_clean enty prtpay surlus""",
    "double precision": "traMonths LAT LOT",
}.items() for c in cols.split()}
ZERO_IS_EMPTY = {"sprtSclCnt", "sprtTrgtMinAge", "sprtTrgtMaxAge", "earnMinAmt", "earnMaxAmt"}  # 온통청년은 '정하지 않음'을 0으로 준다


def col_name(c):
    return "source_key" if c == "_key" else re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", c).lower()


SIDO = {"서울특별시": "서울", "부산광역시": "부산", "대구광역시": "대구", "인천광역시": "인천", "광주광역시": "광주", "대전광역시": "대전",
        "울산광역시": "울산", "세종특별자치시": "세종", "경기도": "경기", "강원특별자치도": "강원", "강원도": "강원", "충청북도": "충북",
        "충청남도": "충남", "전북특별자치도": "전북", "전라북도": "전북", "전라남도": "전남", "경상북도": "경북", "경상남도": "경남",
        "제주특별자치도": "제주"}


def lst(v):
    return [] if v is None or isinstance(v, float) else [str(x) for x in v]


def regions(src, r):
    """(시도 목록, 구 목록). 시도는 짧은 이름(서울, 경기), 온통청년 '서울 전체'는 시도만, '전국'은 {전국}."""
    sido, gu = [], []
    if src == "youthcenter_policy":
        for z in lst(r["zipCdNm"]):
            if z == "전국":
                sido.append(z)
            elif z.endswith(" 전체"):
                sido += z[:-3].split("·")
            else:
                s, _, g = z.partition(" ")
                sido.append(s), g and gu.append(g)
    elif src == "public_recruit":
        sido = lst(r["workRgnNmLst"])
    elif src == "work24_training":
        parts = (first(r["address"]) or "").split()
        sido, gu = parts[:1], parts[1:2]
    elif src == "seoul_culture":
        sido, gu = ["서울"], [r["GUNAME"]] if first(r["GUNAME"]) else []
    else:
        sido, gu = [SIDO.get(r["brtcNm"], r["brtcNm"])], [r["signguNm"]] if first(r["signguNm"]) else []
    return list(dict.fromkeys(sido)), list(dict.fromkeys(gu))


def first(*vs):
    return next((v for v in vs if v is not None and not (isinstance(v, float) and pd.isna(v)) and v != ""), None)


def join(*vs, sep=" · "):
    return sep.join(str(v) for v in vs if first(v) is not None) or None


ITEM = {  # 출처: (item.source, 분류, 원래 키 → item_id, 공통 칸을 만드는 함수)
    "youthcenter_policy": ("policy", "정책", lambda r: r["plcyNo"], lambda r: dict(
        title=r["plcyNm"], org=r["sprvsnInstCdNm"], summary=r["plcyExplnCn"],
        age_min=convert("sprtTrgtMinAge", r["sprtTrgtMinAge"]), age_max=convert("sprtTrgtMaxAge", r["sprtTrgtMaxAge"]),
        apply_start=r["aplyYmd_start"], apply_end=r["aplyYmd_end"], cash_type=r["cashType"],
        url=first(r["aplyUrlAddr"], r["refUrlAddr1"]), tags=lst(r["lclsfNm"]) + lst(r["mclsfNm"]) + lst(r["plcyKywdNm"]))),
    "public_recruit": ("recruit", "일자리", lambda r: str(r["recrutPblntSn"]), lambda r: dict(
        title=r["recrutPbancTtl"], org=r["instNm"], summary=join(r["recrutSeNm"], ", ".join(lst(r["hireTypeNmLst"])) or None),
        apply_start=r["pbancBgngYmd"], apply_end=r["pbancEndYmd"], url=r["srcUrl"],
        tags=lst(r["ncsCdNmLst"]) + lst(r["hireTypeNmLst"]))),
    "work24_training": ("training", "교육훈련", lambda r: f"{r['trprId']}-{r['trprDegr']}", lambda r: dict(  # 주소에 넣기 쉽게 | 대신 -
        title=r["title"], org=r["subTitle"], summary=join(r["trainTarget"], r["wkendNm"]),
        apply_start=r["traStartDate"], apply_end=r["traEndDate"], url=r["titleLink"],
        tags=[t for t in (r["ncsLclsNm"], r["trainTarget"]) if first(t)])),
    "seoul_culture": ("culture", "문화", lambda r: r["_key"], lambda r: dict(
        title=r["TITLE"], org=r["ORG_NAME"], summary=join(r["CODENAME"], r["PLACE"], r["IS_FREE"]),
        apply_start=r["DATE_start"], apply_end=r["DATE_end"], url=first(r["HMPG_ADDR"], r["ORG_LINK"]),
        tags=[t for t in (r["CODENAME"], r["THEMECODE"], r["IS_FREE"]) if first(t)])),
    "myhome_rent": ("housing_rent", "주거", lambda r: r["_key"], None),
    "myhome_sale": ("housing_sale", "주거", lambda r: r["_key"], None),
}
HOUSE_ITEM = lambda r: dict(  # noqa: E731  임대·분양 공통
    title=r["pblancNm"], org=r["suplyInsttNm"], summary=join(r["houseTyNm"], r["hsmpNm"], r["sttusNm"]),
    apply_start=r["beginDe"], apply_end=r["endDe"], url=first(r["url"], r["pcUrl"]),
    tags=[t for t in (r["houseTyNm"], r["recruit_mode"]) if first(t)])
ITEM_COLS = ["item_id", "source", "category", "title", "org", "summary", "region_sido", "region_gu", "age_min", "age_max",
             "apply_start", "apply_end", "always_open", "cash_type", "url", "tags", "content_hash"]


def item_id(source, key):
    """item_id는 80자까지. 문화행사·주거는 원래 키가 길어서(제목|날짜|장소) 짧은 해시로 바꾼다. 원래 키는 상세 표 source_key에 남는다."""
    if source in ("policy", "recruit", "training"):
        return f"{source}:{key}"
    return f"{source}:{hashlib.sha1(str(key).encode()).hexdigest()[:16]}"


def convert(c, v):
    t = TYPES.get(c, "text")
    if t == "text[]":
        return None if v is None or isinstance(v, float) else [str(x) for x in v]
    if pd.isna(v):
        return None
    if t == "bigint":
        return None if c in ZERO_IS_EMPTY and int(v) == 0 else int(v)
    if t == "double precision":  # 좌표에 '37.57~2', '75.69°W' 같은 값이 섞여 있음. 앞의 것만 살린다
        m = re.fullmatch(r"(-?\d+(?:\.\d+)?)(?:~\d+)?", str(v))
        return float(m[1]) if m else None
    return str(v)


def upsert(table, names, pk):
    return (f"INSERT INTO {table} ({', '.join(names)}) VALUES ({', '.join(['%s'] * len(names))}) ON CONFLICT ({pk}) DO UPDATE SET "
            + ", ".join(f"{n} = excluded.{n}" for n in names if n != pk))


PICKS = bc.ROOT / "data" / "gov24_policy.csv"
# 번호는 온통청년처럼 날짜로 시작한다 (보조금24 수정일 + 서비스ID). 챗봇이 앞 8자리로 지난 정책을 가린다
PICK_RULES = {"plcyNo": r"20\d{6}[0-9A-Z]{12}", "zipCdNm": r"전국|서울 전체|서울 \S+구", "cashType": "현금|현금성|아님", "aplyPrdSeCdNm": "특정기간|상시|마감",
              "aplyYmd_start": r"\d{4}-\d\d-\d\d|", "aplyYmd_end": r"\d{4}-\d\d-\d\d|"}


def picks(path=PICKS):
    """보조금24에서 고른 정책. 칸 이름은 온통청년과 같고 목록 칸은 |로 나눈다. 엑셀이 긴 번호를 3.14E+11로 바꿔 저장하기도 해서 모양을 본다."""
    df = pd.read_csv(path, dtype=str, encoding="utf-8-sig")
    unknown = set(df) - set(TABLES["youthcenter_policy"][2].split())
    bad = [f"{r['plcyNo']} {c}" for r in df.fillna("").to_dict("records") for c, rule in PICK_RULES.items() if not re.fullmatch(rule, r[c])]
    if unknown or bad:
        raise SystemExit(f"{path.name}: 모르는 칸 {sorted(unknown)}, 값이 이상한 곳 {bad}")
    for c in df:
        if TYPES.get(c) == "text[]":
            df[c] = [v.split("|") if isinstance(v, str) else None for v in df[c]]
    df["상시"] = df["aplyPrdSeCdNm"] == "상시"
    return df


DATES = bc.ROOT / "data" / "policy_dates.csv"
DATE_RULES = {"plcyNo": r"20\d{6}[0-9A-Z]{12}", "aplyPrdSeCdNm": "특정기간|상시|마감", "aplyYmd_start": r"\d{4}-\d\d-\d\d|",
              "aplyYmd_end": r"\d{4}-\d\d-\d\d|", "checked": r"\d{4}-\d\d-\d\d", "quote": r"(?s).+", "url": r"https?://\S+"}


def fix_dates(df, path=DATES):
    """신청 기간 세 칸을 공고에서 확인한 값으로 바꾼다. 확인한 날 뒤에 온통청년이 고친 정책은 새 글을 따른다(날짜 없는 "마감"은 빼고)."""
    fixes = pd.read_csv(path, dtype=str, encoding="utf-8-sig").fillna("").to_dict("records")
    bad = [f"{f['plcyNo']} {c}" for f in fixes for c, rule in DATE_RULES.items() if not re.fullmatch(rule, f[c])]
    bad += [f"{f['plcyNo']} 기간" for f in fixes if (f["aplyPrdSeCdNm"] == "특정기간") != bool(f["aplyYmd_end"]) or f["aplyYmd_start"] > (f["aplyYmd_end"] or "9")]
    if bad or len({f["plcyNo"] for f in fixes}) != len(fixes):
        raise SystemExit(f"{path.name}: 번호가 겹치거나 값이 이상한 곳 {bad}")
    fixes, rows = {f["plcyNo"]: f for f in fixes}, df.to_dict("records")
    for r in rows:
        f = fixes.get(r["plcyNo"])
        # 해가 바뀌면 온통청년이 날짜도 없이 "마감"으로 한꺼번에 바꾼다. 확인한 날짜가 더 정확하니 지우지 않는다
        bare = r["aplyPrdSeCdNm"] == "마감" and pd.isna(r["aplyYmd_end"])
        if f and (bare or not str(r["lastMdfcnDt"])[:10] > f["checked"]):
            r.update({c: f[c] or None for c in ("aplyPrdSeCdNm", "aplyYmd_start", "aplyYmd_end")}, 상시=f["aplyPrdSeCdNm"] == "상시")
    return rows


def statements(src):
    """(item 넣기 문장, item 행들, 상세 표 넣기 문장, 상세 표 행들)"""
    table, _, cols = TABLES[src]
    cols = cols.split()
    source, category, key, common = ITEM[src]
    common = common or HOUSE_ITEM
    df = pd.read_parquet(pp2.PREP2 / f"{src}.parquet")
    rows = fix_dates(pd.concat([df, picks()], ignore_index=True)) if src == "youthcenter_policy" else df.to_dict("records")
    items, details = [], []
    for r in rows:
        iid = item_id(source, key(r))
        detail = tuple(convert(c, r[c]) for c in cols)
        sido, gu = regions(src, r)
        it = {"item_id": iid, "source": source, "category": category, "region_sido": sido, "region_gu": gu,
              "always_open": r.get("상시") is True, "cash_type": None, "age_min": None, "age_max": None, **common(r),
              "content_hash": hashlib.sha256(json.dumps(detail, default=str, ensure_ascii=False).encode()).hexdigest()}
        it = {k: None if isinstance(v, float) and pd.isna(v) else v for k, v in it.items()}
        for c in ("apply_start", "apply_end"):  # 날짜 칸은 convert로 NaT/NaN → None
            it[c] = convert("beginDe", it[c])
        it["title"] = it["title"] or "(제목 없음)"
        items.append(tuple(it[c] for c in ITEM_COLS))
        details.append((iid, *detail))
    names = ["item_id"] + [col_name(c) for c in cols]
    return (upsert("item", ITEM_COLS, "item_id") + ", is_active = true, updated_at = now()", items,
            upsert(table, names, "item_id"), details)


assert [col_name(c) for c in ("plcyNm", "aplyYmd_start", "ORG_NAME", "refUrlAddr1", "_key")] == ["plcy_nm", "aply_ymd_start", "org_name", "ref_url_addr1", "source_key"]
assert convert("LAT", "37.57~2") == 37.57 and convert("LOT", "75.6917°W") is None and convert("sprtTrgtMaxAge", "0") is None and convert("prtpay", 0) == 0
assert regions("youthcenter_policy", {"zipCdNm": ["서울 전체", "경기 수원시", "광주·전남 전체"]}) == (["서울", "경기", "광주", "전남"], ["수원시"])
assert regions("youthcenter_policy", {"zipCdNm": ["전국"]}) == (["전국"], [])
assert regions("myhome_rent", {"brtcNm": "경기도", "signguNm": "양산시"}) == (["경기"], ["양산시"])
assert item_id("policy", "2026") == "policy:2026" and len(item_id("culture", "x" * 300)) == len("culture:") + 16


FINAL = bc.ROOT / "data" / "final"


def export():
    """DB에 넣는 행 그대로 data/final/<표>.parquet 로 저장 (검토 화면 '최종' 묶음, 팀 공유용). DB 접속 없이 돈다."""
    FINAL.mkdir(parents=True, exist_ok=True)
    items = []
    for src, (table, _, cols) in TABLES.items():
        _, it, _, det = statements(src)
        items += it
        df = pd.DataFrame(det, columns=["item_id"] + [col_name(c) for c in cols.split()])
        df.insert(0, "_key", df["item_id"])
        df.to_parquet(FINAL / f"{table}.parquet")
    df = pd.DataFrame(items, columns=ITEM_COLS)
    df.insert(0, "_key", df["item_id"])
    df.to_parquet(FINAL / "item.parquet")
    print(f"data/final: item {len(items)}행 + 상세 표 {len(TABLES)}개")


def load_sources(cur, sources=TABLES, prepared=None):
    """지정한 출처들을 현재 트랜잭션에 넣는다. prepared에 미리 만든 statements 결과가 있으면 다시 읽지 않는다."""
    counts = {}
    for src in sources:
        table = TABLES[src][0]
        item_sql, items, detail_sql, details = prepared[src] if prepared and src in prepared else statements(src)
        if not items:
            raise SystemExit(f"{src}: 0행이라 멈춤")
        source = ITEM[src][0]
        # shortcut: 보조금24에서 고른 정책도 안 꺼진다, 번호를 바꾸거나 목록에서 빼면 DB에서 직접 끄기
        if source != "policy":  # 해가 바뀌면 온통청년이 계속 하는 제도까지 내려서 정책은 끄지 않는다
            cur.execute("UPDATE item SET is_active = false WHERE source = %s", (source,))
        cur.executemany(item_sql, items)
        cur.executemany(detail_sql, details)
        n = cur.execute(
            "SELECT count(*) FROM item WHERE source = %s AND is_active AND item_id = ANY(%s)",
            (source, [row[0] for row in items]),
        ).fetchone()[0]
        if n != len(items):  # 키가 겹치면 여기서 걸린다
            raise SystemExit(f"{table}: 파일 {len(items)}행, DB {n}행이라 되돌림")
        print(f"{table:14s} {n:5d}행")
        counts[src] = n
    return counts


def main():
    if "--export" in sys.argv:
        return export()
    import psycopg
    sys.path.insert(0, str(bc.ROOT))
    import app.config  # noqa: F401  (.env 로드)
    with psycopg.connect(os.environ["DATABASE_URL"]) as db, db.cursor() as cur:  # 하나라도 실패하면 전부 되돌린다
        if cur.execute("SELECT to_regclass('public.item')").fetchone()[0] is None:
            cur.execute(bc.Path(__file__).with_name("schema.sql").read_text(encoding="utf-8"))
            print("schema.sql로 표를 만들었음")
        load_sources(cur)
    # DB에 다 넣고 나서 부른다. AI가 오류 나도 넣은 데이터는 남고, pay_to.py만 다시 돌리면 된다
    print("새 현금 정책을 AI가 읽는 중 (여기서 오류가 나면 pay_to.py만 다시 돌리기)")
    import pay_to
    pay_to.main()


if __name__ == "__main__":
    main()
