"""DB의 공고 → 검색용 글(search_docs.jsonl, item_doc_map.csv)과 공고 목록(item.parquet). DB는 읽기만 하고 LLM은 부르지 않는다

사용: .env에 DATABASE_URL을 넣고 .venv/bin/python -m app.rag.build_search_text
     지금 파일을 두고 다른 폴더에 먼저 만들어 보기: ... -m app.rag.build_search_text --out data/rag_db

한 줄 = 문서 1건
  doc_id    묶음 열쇠 (정책·채용·문화 = 행, 훈련 = 과정, 주거 = 공고)
  replaced_item_ids  글이 같아 빠진 이전 주택 공고의 행 (주택만)
  item_ids  이 문서가 대표하는 item 행 (지역·마감 필터와 화면 연결은 이걸로)
  header    제목·지역 등 머리말  (RET-03-4에서 붙임/안 붙임 비교용으로 분리)
  sections  {칸 묶음 이름: 글}  (RET-03 B안은 이걸 그대로 조각으로 씀)
  text      header + sections   (RET-03 A안)
  meta      숫자·날짜 원래 값   (필터·검증용, 임베딩하지 않음)
  check     원문 확인이 필요한 칸과 이유
"""
import argparse
import html
import json
import os
import re
from pathlib import Path

import pandas as pd
import psycopg

from .. import config

OUT = config.DATA / "rag"
CONNECT_TIMEOUT_SECONDS = 15

# ── 값 정리 ────────────────────────────────────────────────────────────────
URL = re.compile(r"(?:https?://|www\.)[^\s가-힣)\]>」]+")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"☎?\s*0\d{1,2}[-.)\s]\d{3,4}[-.\s]\d{4}(?:\s*[~,]\s*\d{1,4})*")
# 실제 HTML 태그 이름만 지운다. <제11기 은평 청년네트워크> 같은 꺾쇠 제목은 남긴다.
TAG = re.compile(r"</?(?:br|p|div|span|b|i|u|a|li|ul|ol|td|tr|th|table|tbody|img|strong|font)\b[^>]*>", re.I)
BULLET = "○●◦❍◎□■▣◆◇▶▷►☞★☆※◈✔✓❑➢•"
LINE_HEAD = re.compile(rf"^[\s{BULLET}*#·ㆍ∙‧･-]*(?:ㅇ\s+)?[\s{BULLET}*·-]*")
# "공고문 참조", "홈페이지 확인"처럼 내용 없이 다른 곳을 가리키는 말
PLACE = r"(?:공고문?|모집공고|공지사항|홈페이지|누리집|사이트|첨부\s?파일|첨부|붙임|별첨|안내문|모집요강|입시요강|원문 링크|세부내역|내용)"
REFER = re.compile(rf"{PLACE}[^\n.]{{0,14}}(?:참조|참고|확인)")
VARIES = re.compile(r"(?:별|따라)\s*(?:로\s*)?상이")
# 가리키는 말을 뺐을 때 남아도 정보로 치지 않는 말
FILLER = re.compile(
    rf"{PLACE}|참조|참고|확인|상이|자세한|상세|세부|사항|내용|개별|사업|별도|신청|지원|자격|제출|서류|요건|응시|"
    r"우대|조건|직종|분야|프로그램|유형|트랙|대회|장르|과정|기관|학교|대학|시군|전형|절차|채용|모집|시행지침|"
    r"해당|하단|등|및|각|별|의|은|는|을|를|에|에서|으로|로|과|와|이|가|할|것|필요|필수|하여|해|따라|따름|"
    r"주시기|바랍니다|바람|하시기|합니다|함|요망|문의")
NOTHING = {"해당사항 없음", "해당없음", "해당 없음", "없음", "-", ".", "x", "X", "상", "제한없음", "제한 없음"}


def clean(v):
    """기호·주소·연락처를 지운 글. 줄 나눔은 남긴다. 내용이 없으면 ''."""
    if not isinstance(v, str):
        return ""
    s = html.unescape(html.unescape(v))
    s = TAG.sub("\n", s)
    s = re.sub(r"[\u200b-\u200f\ufeff\ue000-\uf8ff\ufe0e\ufe0f]|🏠", "", s).replace("\xa0", " ")
    s = s.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ").replace("**", "").replace('""', '"')
    s = re.sub(r"\?([가-힣 ]{2,20}(?:법|법률|규정))\?", r"「\1」", s)  # 깨진 낫표: ?병역법?
    s = re.sub(r"[･‧•∙・ㆍ]", "·", s)
    s = URL.sub("", s)
    s = EMAIL.sub("", s)
    s = PHONE.sub("", s)
    s = re.sub(r"\(\s*[/,:]?\s*\)|\[\s*\]|<\s*>", "", s)
    out = []
    for line in s.split("\n"):
        line = LINE_HEAD.sub("", line)
        line = re.sub(r"\s*[▷▶►➡→]\s*", " → ", line)
        line = re.sub(f"[{BULLET}]", " ", line)
        line = re.sub(r"\s+", " ", line).strip()
        if line and re.search(r"[0-9A-Za-z가-힣]", line):
            out.append(line)
    return "\n".join(out)


# 조건을 한정하는 말. 가리키는 줄이라도 이 말이 있으면 원문 그대로 남긴다.
#   '전연령 (프로그램별 상이)'를 '전연령'으로 줄이면 '모두 가능'으로 뜻이 바뀐다.
LIMITS = re.compile(
    r"상이|별도|(?<!전형)(?<!개)(?<!특)(?<=[가-힣])\s?별(?!첨)|따라|따름|제외|학력|전공|연령|경력|장애인|"
    r"신청서|증명서|계획서|참고사항|^\d+\.\s*\S+\s확인$")


def drop_line(line):
    """가리키기만 하고 조건을 한정하는 말도 없는 줄인가. 이런 줄만 뺀다."""
    return refer_only(line) and not LIMITS.search(line)


def refer_only(line):
    """'공고문 참조'처럼 가리키기만 하는 줄인가."""
    if len(line) > 60 or not (REFER.search(line) or VARIES.search(line)):
        return False
    return len(re.sub(r"[^0-9A-Za-z가-힣]", "", FILLER.sub("", line))) <= 4


def field(row, col, check, label):
    """칸 하나 → 글. 가리키기만 하는 줄은 빼고, 조건을 한정하는 줄은 남긴다. 둘 다 check에 표시."""
    lines = [x for x in clean(row.get(col)).split("\n") if x]
    if any(refer_only(x) for x in lines):
        check.append(f"{label}: 원문 참조")
    text = "\n".join(x for x in lines if not drop_line(x))
    return "" if text.strip(" .") in NOTHING else text


def names(v):
    """목록 칸 → 이름들. '제한없음'은 뺀다(거의 모든 행에 있어 구분에 도움이 안 됨)."""
    v = [v] if isinstance(v, str) else list(v) if hasattr(v, "__iter__") else []
    return [x.replace("･", "·").replace(".", "·") for x in v if x and x != "제한없음"]


def day(v):
    if v is None or pd.isna(v):
        return ""
    d = pd.Timestamp(v)
    return f"{d.year}년 {d.month}월 {d.day}일"


def period(a, b):
    a, b = day(a), day(b)
    return f"{a} ~ {b}" if a and b else f"{a}부터" if a else f"{b}까지" if b else ""


def won(v):
    """19760000 → '1,976만원', 255300 → '25만 5,300원'."""
    if v is None or pd.isna(v) or int(float(v)) == 0:
        return ""
    v = int(float(v))
    eok, man, rest = v // 10**8, v % 10**8 // 10**4, v % 10**4
    parts = [f"{eok:,}억" if eok else "", f"{man:,}만" if man else "", f"{rest:,}" if rest else ""]
    return " ".join(p for p in parts if p) + "원"


def won_range(s):
    s = s.dropna()
    s = s[s > 0]
    if s.empty:
        return ""
    lo, hi = won(s.min()), won(s.max())
    return lo if lo == hi else f"{lo} ~ {hi}"


def regions(v):
    v = [x.removesuffix(" 전체") for x in names(v)]
    if len(v) <= 5:
        return ", ".join(v)
    seoul = [x for x in v if x.startswith("서울")]
    return ", ".join(seoul[:3] + [f"그 밖의 지역 {len(v) - len(seoul[:3])}곳"])


def short_sido(v):
    """'서울특별시' → '서울'. 정책·훈련 쪽 표기와 맞춘다."""
    v = {"충청북도": "충북", "충청남도": "충남", "전라북도": "전북", "전라남도": "전남", "경상북도": "경북", "경상남도": "경남"}.get(v, v)
    return re.sub(r"(?:통합특별시|특별자치시|특별자치도|특별시|광역시|도)$", "", v)


def num(v):
    return None if v is None or pd.isna(v) else int(float(v))


def join(pairs):
    """(이름, 값) → '이름: 값' 줄. 값이 없으면 줄을 통째로 뺀다."""
    return "\n".join(f"{k}: {v}" if k else v for k, v in pairs if v)


def make(source, doc_id, item_ids, header, sections, meta, check):
    header = join(header)
    sections = {k: t for k, v in sections.items() if (t := join(v))}
    return {"doc_id": doc_id, "source": source, "item_ids": item_ids, "header": header, "sections": sections,
            "text": "\n".join([header, *sections.values()]), "meta": meta, "check": sorted(set(check))}


# ── 출처별 규칙 ────────────────────────────────────────────────────────────
def policy(df):
    for r in df.to_dict("records"):
        ck = []
        f = lambda col, label: field(r, col, ck, label)
        lo, hi = num(r["sprt_trgt_min_age"]), num(r["sprt_trgt_max_age"])
        hi = None if hi and hi >= 99 else hi  # 99·100·999 = 상한 없음
        age = f"만 {lo}세 ~ {hi}세" if lo and hi else f"만 {lo}세 이상" if lo else f"만 {hi}세 이하" if hi else ""
        extra, income_note = f("add_aply_qlfc_cnd_cn", "추가 자격"), f("earn_etc_cn", "소득 조건")
        # '기타'는 둘로 나눈다: 조건이 글로 적혀 있음(글을 읽고 답함) / 글도 없음(원문 안내)
        # '모집공고 참고'처럼 가리키는 줄만 있으면 조건이 적힌 것이 아니므로 글 없음
        written = lambda note: any(x and not refer_only(x) for x in note.split("\n"))
        other = lambda label, note: ck.append(f"{label}: 기타 조건({'글 있음' if written(note) else '글 없음'})")
        cond = []
        for col, label in [("job_cd_nm", "취업 상태"), ("school_cd_nm", "학력"), ("plcy_major_cd_nm", "전공"),
                           ("sbiz_cd_nm", "특화 분야"), ("mrg_stts_cd_nm", "결혼")]:
            v = names(r[col])
            if "기타" in v:
                other(label, extra)
            cond.append((label, ", ".join(x for x in v if x != "기타")))
        mx = r["earn_max_amt"]
        income = ""
        if r["earn_cnd_se_cd_nm"] == "연소득" and not pd.isna(mx) and mx > 0:
            income = f"연소득 {won(mx if mx >= 10**6 else mx * 10**4)} 이하"  # 단위 만원, 원으로 적힌 행이 섞여 있음
        elif r["earn_cnd_se_cd_nm"] == "기타":
            other("소득", income_note)
        when = {"상시": "상시 신청", "마감": "신청 마감"}.get(r["aply_prd_se_cd_nm"]) or period(r["aply_ymd_start"], r["aply_ymd_end"])
        if not when:
            ck.append("신청 기간: 날짜 없음")
        yield make(
            "policy", r["item_id"], [r["item_id"]],
            [("정책명", clean(r["plcy_nm"])), ("분야", " > ".join(names(r["lclsf_nm"])[:1] + names(r["mclsf_nm"])[:1])),
             ("키워드", ", ".join(names(r["plcy_kywd_nm"]))), ("지역", regions(r["zip_cd_nm"])),
             ("기관", clean(r["sprvsn_inst_cd_nm"]))],
            {"지원내용": [("설명", f("plcy_expln_cn", "설명")), ("지원 내용", f("plcy_sprt_cn", "지원 내용"))],
             "자격": [("나이", age), *cond, ("소득", income), ("소득 조건", income_note),
                    ("추가 자격", extra), ("참여 제한", f("ptcp_prp_trgt_cn", "참여 제한"))],
             "신청": [("신청 기간", when), ("신청 방법", f("plcy_aply_mthd_cn", "신청 방법")),
                    ("심사", f("srng_mthd_cn", "심사")), ("제출 서류", f("sbmsn_dcmnt_cn", "제출 서류"))]},
            {"age_min": lo, "age_max": hi, "apply_status": r["aply_prd_se_cd_nm"], "apply_start": r["aply_ymd_start"],
             "apply_end": r["aply_ymd_end"], "cash_type": r["cash_type"], "income_max_raw": num(mx)}, ck)


def recruit(df):
    for r in df.to_dict("records"):
        ck = []
        f = lambda col, label: field(r, col, ck, label)
        yield make(
            "recruit", r["item_id"], [r["item_id"]],
            [("채용공고", clean(r["recrut_pbanc_ttl"])), ("기관", r["inst_nm"]), ("직무", ", ".join(names(r["ncs_cd_nm_lst"]))),
             ("고용형태", ", ".join(names(r["hire_type_nm_lst"]))), ("근무지역", regions(r["work_rgn_nm_lst"])),
             ("구분", r["recrut_se_nm"])],
            {"자격": [("학력", ", ".join(names(r["acbg_cond_nm_lst"]))), ("지원 자격", f("aply_qlfc_cn", "지원 자격")),
                    ("우대 조건", f("pref_cond_cn", "우대 조건"))],
             "신청": [("접수 기간", period(r["pbanc_bgng_ymd"], r["pbanc_end_ymd"])),
                    ("전형 절차", f("scrnprcdr_mthd_expln", "전형 절차"))]},
            {"apply_start": r["pbanc_bgng_ymd"], "apply_end": r["pbanc_end_ymd"], "headcount": num(r["recrut_nope"])}, ck)


def culture(df):
    for r in df.to_dict("records"):
        ck = []
        f = lambda col, label: field(r, col, ck, label)
        fee = f("use_fee", "요금")
        if r["is_free"] == "무료" and re.search(r"[1-9][\d,]*\s*원", fee):
            ck.append("요금: 무료 표시인데 금액이 있음")
        yield make(
            "culture", r["item_id"], [r["item_id"]],
            [("행사명", clean(r["title"])), ("분류", ", ".join(x for x in [r["codename"], r["themecode"]] if x and x != "기타")),
             ("지역", f"서울 {r['guname']}" if (r["guname"] or "").endswith("구") else r["guname"]), ("장소", clean(r["place"]))],
            {"내용": [("행사 기간", period(r["date_start"], r["date_end"])), ("이용 대상", f("use_trgt", "이용 대상")),
                    ("요금", ", ".join(dict.fromkeys(x for x in [r["is_free"], fee] if x and x != "0원"))),
                    ("프로그램", f("program", "프로그램")), ("기타 내용", f("etc_desc", "기타 내용"))]},
            {"date_start": r["date_start"], "date_end": r["date_end"], "is_free": r["is_free"]}, ck)


def training(df):
    for tid, g in df.sort_values(["tra_start_date", "trpr_degr"]).groupby("trpr_id", sort=False):
        r = g.iloc[0].to_dict()
        months = sorted({float(m) for m in g["tra_months"].dropna()})
        length = "" if not months else f"약 {months[0]:g}개월" if len(months) == 1 else f"약 {months[0]:g}~{months[-1]:g}개월"
        yield make(
            "training", f"training:{tid}", g["item_id"].tolist(),
            [("훈련과정", clean(r["title"].replace("_", " "))), ("분야", r["ncs_lcls_nm"].replace(".", "·")),
             ("훈련기관", clean(r["sub_title"])), ("지역", r["address"])],
            {"내용": [("훈련 유형", r["train_target"]), ("수업", "·".join(g["wkend_nm"].dropna().unique())), ("기간", length),
                    ("훈련비", won(r["course_man"])), ("관련 자격증", ", ".join(names(r["certificate"])))]},
            {"course_man": num(r["course_man"]), "real_man": num(r["real_man"]),
             "rounds": [{"item_id": x.item_id, "start": x.tra_start_date, "end": x.tra_end_date} for x in g.itertuples()]}, [])


def housing(df, source):
    rent = source == "housing_rent"
    # 단지 순서가 공고마다 같아야 정정공고의 글이 같은지 알아볼 수 있다
    for pid, g in df.sort_values(["pblanc_id", "house_sn"]).groupby("pblanc_id", sort=False):
        r = g.iloc[0].to_dict()
        area = (g["brtc_nm"].map(short_sido) + " " + g["signgu_nm"].fillna("")).str.strip().unique().tolist()
        homes = g["hsmp_nm"].dropna().unique().tolist()
        price = ([("보증금", won_range(g["rent_gtn_clean"])), ("월 임대료", won_range(g["mt_rntchrg_clean"]))] if rent
                 else [("계약금", won_range(g["enty"].astype(float))), ("중도금", won_range(g["prtpay"].astype(float))),
                       ("잔금", won_range(g["surlus"].astype(float)))])
        yield make(
            source, f"{source}:{pid}", g["item_id"].tolist(),
            [("주택 공고", clean(r["pblanc_nm"])), ("유형", f"공공임대, {r['suply_ty_nm']}" if rent else "공공분양"),
             ("지역", ", ".join(area)), ("공급기관", r["suply_instt_nm"])],
            {"내용": [("주택 종류", ", ".join(g["house_ty_nm"].dropna().unique())), ("단지", ", ".join(homes)), *price,
                    ("접수 기간", period(r["begin_de"], r["end_de"])),
                    ("모집 방식", r["recruit_mode"] if isinstance(r["recruit_mode"], str) else "")]},
            {"apply_start": r["begin_de"], "apply_end": r["end_de"], "row_count": len(g)},
            [] if not rent or g["rent_gtn_clean"].notna().any() else ["보증금: 값 없음"])


def drop_reposted(docs):
    """정정공고처럼 글이 완전히 같은 주택 공고는 공고 번호가 큰(나중) 것만 남긴다."""
    same = {}
    for d in docs:
        same.setdefault(d["text"], []).append(d)
    kept = []
    for group in same.values():
        *old, new = sorted(group, key=lambda d: int(d["doc_id"].split(":")[1]))
        new["replaced_item_ids"] = [i for d in old for i in d["item_ids"]]
        kept.append(new)
    return kept


def read(db, table):
    """이번 수집에 있는 공고만. DB는 행 순서를 정해 주지 않아서, 순서를 고정해야 임베딩을 다시 만들지 않는다"""
    cur = db.execute(f"SELECT t.* FROM {table} t JOIN item i USING (item_id) WHERE i.is_active ORDER BY item_id")
    rows = cur.fetchall()
    if not rows:
        raise SystemExit(f"DB의 {table}에 쓸 공고가 없어요. 지금 파일을 빈 것으로 바꾸지 않게 멈춰요.")
    return pd.DataFrame(rows, columns=[c.name for c in cur.description], dtype=object)


def main(db: psycopg.Connection, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    docs = [*policy(read(db, "policy")), *recruit(read(db, "recruit")), *culture(read(db, "culture_event")),
            *training(read(db, "training")), *drop_reposted(housing(read(db, "housing_rent"), "housing_rent")),
            *drop_reposted(housing(read(db, "housing_sale"), "housing_sale"))]
    items = read(db, "item")[["item_id", "title", "url"]].astype("string")
    # 중간에 끊겨도 반쪽 파일이 남지 않게 모두 다 쓴 뒤 이름을 바꾼다
    names_out = ["search_docs.jsonl", "item_doc_map.csv", "item.parquet"]
    docs_tmp, map_tmp, items_tmp = partial = [out / f"{name}.partial" for name in names_out]
    with docs_tmp.open("w", encoding="utf-8") as fp:
        for d in docs:
            fp.write(json.dumps(d, ensure_ascii=False, default=str) + "\n")
    # 평가용 연결표: 원본 행(item_id) → 검색 문서(doc_id). replaced = 같은 글의 이전 공고 행
    links = [(i, d["doc_id"], kind) for d in docs
             for kind, ids in [("current", d["item_ids"]), ("replaced", d.get("replaced_item_ids", []))] for i in ids]
    pd.DataFrame(links, columns=["item_id", "doc_id", "kind"]).to_csv(map_tmp, index=False)
    items.to_parquet(items_tmp)
    for path, name in zip(partial, names_out):
        os.replace(path, out / name)
    s = pd.DataFrame({"source": [d["source"] for d in docs], "items": [len(d["item_ids"]) for d in docs],
                      "len": [len(d["text"]) for d in docs], "check": [bool(d["check"]) for d in docs]})
    print(s.groupby("source").agg(docs=("len", "size"), items=("items", "sum"), len_med=("len", "median"),
                                  len_p95=("len", lambda x: x.quantile(.95)), len_max=("len", "max"), check=("check", "sum")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=OUT, help="만들 폴더 (기본: data/rag)")
    args = parser.parse_args()
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=CONNECT_TIMEOUT_SECONDS) as conn:
        conn.read_only = True
        main(conn, args.out)
