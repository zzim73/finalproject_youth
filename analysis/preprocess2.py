"""2차 전처리: data/prep/<출처>.parquet (1차 결과) → data/prep2/<출처>.parquet
원칙 (팀 합의)
  - 값을 고치고 새 칸을 만드는 처리만. 행·칸은 지우지 않는다 (_key 포함).
    예외: 문화행사 STRTDATE·END_DATE (DATE_start·DATE_end와 같은 값)
  - 오늘 날짜·지역으로 거르지 않는다 (검색할 때 한다)
  - 확인할 것은 check_needed (list) 하나에 모은다: 1차의 '칸 이름' + 2차의 '이유 글자'
  - 코드 → 한글 칸은 API 방식대로 <코드칸>Nm (예: jobCd → jobCdNm), 코드 칸 바로 뒤에 둔다
  - LLM이 필요한 처리(문화행사 요금 구조화, 지원금 최종 판단)는 다음 단계로 미룸

사용: .venv/bin/python analysis/preprocess2.py
"""
import calendar, re
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import numpy as np
import pandas as pd
import build_clean as bc
import preprocess as pp

PREP2 = bc.ROOT / "data" / "prep2"


def as_list(v):
    return list(v) if isinstance(v, (list, tuple, np.ndarray)) else None


def add_check(df, mask, reason):
    """check_needed(list)에 이유 글자를 더한다. 칸이 없으면 만든다."""
    if "check_needed" not in df:
        df["check_needed"] = None
    df["check_needed"] = [(as_list(v) or []) + [reason] if m else (as_list(v) or None)
                          for v, m in zip(df["check_needed"], mask)]


def put_after(df, col, new, values):
    """새 칸을 col 바로 뒤에 넣는다 (같은 이름이 있으면 바꾼다)."""
    if new in df:
        df = df.drop(columns=new)
    df.insert(df.columns.get_loc(col) + 1, new, values)
    return df


# ── 온통청년 정책 ───────────────────────────────────────────
CODES = {  # 공식 API 코드표 (온통청년 API코드정보.xlsx)
    "pvsnInstGroupCd": {"0054001": "중앙부처", "0054002": "지자체"},
    "plcyPvsnMthdCd": {"0042001": "인프라 구축", "0042002": "프로그램", "0042003": "직접대출", "0042004": "공공기관",
                       "0042005": "계약(위탁운영)", "0042006": "보조금", "0042007": "대출보증", "0042008": "공적보험",
                       "0042009": "조세지출", "0042010": "바우처", "0042011": "정보제공", "0042012": "경제적 규제", "0042013": "기타"},
    "plcyAprvSttsCd": {"0044001": "신청", "0044002": "승인", "0044003": "반려", "0044004": "임시저장"},
    "aplyPrdSeCd": {"0057001": "특정기간", "0057002": "상시", "0057003": "마감"},
    "bizPrdSeCd": {"0056001": "특정기간", "0056002": "기타"},
    "mrgSttsCd": {"0055001": "기혼", "0055002": "미혼", "0055003": "제한없음"},
    "earnCndSeCd": {"0043001": "무관", "0043002": "연소득", "0043003": "기타"},
    "plcyMajorCd": {"0011001": "인문계열", "0011002": "사회계열", "0011003": "상경계열", "0011004": "이학계열", "0011005": "공학계열",
                    "0011006": "예체능계열", "0011007": "농산업계열", "0011008": "기타", "0011009": "제한없음"},
    "jobCd": {"0013001": "재직자", "0013002": "자영업자", "0013003": "미취업자", "0013004": "프리랜서", "0013005": "일용근로자",
              "0013006": "(예비)창업자", "0013007": "단기근로자", "0013008": "영농종사자", "0013009": "기타", "0013010": "제한없음"},
    "schoolCd": {"0049001": "고졸 미만", "0049002": "고교 재학", "0049003": "고졸 예정", "0049004": "고교 졸업", "0049005": "대학 재학",
                 "0049006": "대졸 예정", "0049007": "대학 졸업", "0049008": "석·박사", "0049009": "기타", "0049010": "제한없음"},
    "sbizCd": {"0014001": "중소기업", "0014002": "여성", "0014003": "기초생활수급자", "0014004": "한부모가정", "0014005": "장애인",
               "0014006": "농업인", "0014007": "군인", "0014008": "지역인재", "0014009": "기타", "0014010": "제한없음"},
}
CONDITION = {"mrgSttsCd", "earnCndSeCd", "plcyMajorCd", "jobCd", "schoolCd", "sbizCd"}  # 1차에서 제한없음 → null 로 바꾼 조건 칸

SIDO = {"11": "서울", "12": "광주·전남", "26": "부산", "27": "대구", "28": "인천", "29": "광주", "30": "대전", "31": "울산", "36": "세종",
        "41": "경기", "43": "충북", "44": "충남", "46": "전남", "47": "경북", "48": "경남", "50": "제주", "51": "강원", "52": "전북"}
# shortcut: '12'는 공식 표가 없어 데이터로 추정(광주 5구 + 전남 시·군이 한 앞자리), 행정표준코드를 받으면 바꾼다
SEOUL_GU = {"11110": "종로구", "11140": "중구", "11170": "용산구", "11200": "성동구", "11215": "광진구", "11230": "동대문구",
            "11260": "중랑구", "11290": "성북구", "11305": "강북구", "11320": "도봉구", "11350": "노원구", "11380": "은평구",
            "11410": "서대문구", "11440": "마포구", "11470": "양천구", "11500": "강서구", "11530": "구로구", "11545": "금천구",
            "11560": "영등포구", "11590": "동작구", "11620": "관악구", "11650": "서초구", "11680": "강남구", "11710": "송파구", "11740": "강동구"}


def zip_names(codes, nations):
    """거주지역 코드 목록 → ['전국'] / ['서울 전체', '경기 일부'] / ['서울 은평구'] 처럼 짧게.
    전체 = 그 시도 번호가 전부 있음, 전국 = 모든 시도가 전체.
    nations: 전국 대상 정책들의 코드 묶음들 (시군구 개편 전후로 번호 목록이 여러 개라 하나라도 다 있으면 전체)"""
    codes = set(as_list(codes) or [])
    if not codes:
        return None
    out, whole = [], set()
    for p in sorted({c[:2] for c in codes}):
        mine = {c for c in codes if c[:2] == p}
        sido = SIDO.get(p, p)
        seen = Counter(frozenset(c for c in n if c[:2] == p) for n in nations)
        refs = [r for r, k in seen.items() if r and k >= 2]  # 한 번만 나온 목록은 번호가 빠진 것이라 기준으로 쓰지 않음
        if mine >= SEOUL_GU.keys() if p == "11" else any(mine >= r for r in refs):
            whole.add(p)
            out.append(f"{sido} 전체")
        elif p == "11":
            out += [f"서울 {SEOUL_GU.get(c, c)}" for c in sorted(mine)]
        else:
            out.append(f"{sido} 일부")
    # 광주·전남은 한 앞자리(12) 또는 따로(29·46)
    return ["전국"] if whole >= SIDO.keys() - {"29", "46"} or whole >= SIDO.keys() - {"12"} else out


# 지원금 종류: 현금(통장 입금) / 현금성(갚지 않는 돈 가치: 이용권·할인·이자 대신 납부) / 아님(대출·보증·교육 등)
# 금액이 '지원내용'이 아니라 '정책 설명'에만 있는 정책이 많아서 두 칸을 같이 읽는다
PAY = r"지급|지원금|수당|장려금|보조금|장학금|생활비|활동비|돌봄비|환급"
CASH = PAY + r"|\d[\d,]*\s*만\s*원|\d[\d,]*\s*원"
STRONG = r"수당|장학금|생활비|돌봄비|환급|현금|계좌|입금|임차료\s*지원|월세\s*지원"  # 이용권과 같이 있어도 현금
NEAR = r"이용권|바우처|상품권|할인|감면|보증료\s*지원|초입금|이자\s*(?:비용\s*)?(?:를\s*)?(?:지원|보전)|이차보전|대신\s*납부|지역화폐"
FIRM = r"사업주|기업\s*대상|채용\s*기업|고용\s*기업|기업에\s*지원"
WAGE = r"인건비"  # 기관·기업에 주는 인턴 인건비는 '1인당'이 있어도 청년 지원금이 아님
YOUTH = r"청년에게|참여\s*청년|청년\s*본인|1인당|개인당|청년\s*1인"
PRIZE = r"대회|공모전|시상|경진"
DEBT = r"채무조정|신용회복"  # 있던 빚을 정리해 주는 것은 새로 받는 돈이 아님 (초입금을 대신 내 주면 현금성)
RUN = r"(?:센터|시설|기관|플랫폼)\s*(?:운영|구축)"  # 기관 운영 사업은 설명에 '청년수당' 같은 말이 있어도 청년에게 주는 돈이 아님
LOAN, VOUCHER, TAX = ("0042003", "0042007"), "0042010", "0042009"


def cash_type(df):
    text = df["plcyNm"].fillna("") + " " + df["plcySprtCn"].fillna("") + " " + df["plcyExplnCn"].fillna("")
    code = df["plcyPvsnMthdCd"].astype(str)
    has = lambda pat: text.str.contains(pat)
    title = df["plcyNm"].fillna("")
    no = ((has(FIRM) & ~has(YOUTH)) | has(WAGE) | (has(DEBT) & ~has(r"초입금")) | (has(PRIZE) & ~has(r"수당|장려금|지원금|장학금"))
          | title.str.contains(RUN))
    loan = code.isin(LOAN)
    near = has(NEAR) | (code == VOUCHER) | (code == TAX)
    cash = has(CASH) | (code == "0042006")
    out = pd.Series("아님", index=df.index)
    out[cash] = "현금"
    out[near & ~has(STRONG)] = "현금성"  # '이용권(카드) 지급'처럼 지급이 있어도 이용권이면 현금성
    out[loan] = "아님"
    out[loan & has(NEAR)] = "현금성"  # 대출 자체는 갚아야 하지만 이자를 대신 내 주면 현금성
    out[no] = "아님"
    out[has(DEBT) & has(r"초입금")] = "현금성"  # 빚 갚기 첫 납입금을 대신 내 줌
    return out


# 사업기간 글(bizPrdEtcCn) → 날짜. 연도만 있으면 1월 1일 ~ 12월 31일, 월까지면 그 달 첫날 ~ 마지막 날
_SIDE = re.compile(r"(?:'(\d{2})|(\d{4})|(?<!\d)(\d{2})(?=\s*\.\s*\d{1,2}\s*\.\s*\d{1,2}))"  # 연도: '25 / 2025 / 26.3.16 의 26
                   r"(?:\s*(?:년|\.|-)?\s*(\d{1,2})\s*(?:월|\.|-)?(?:\s*(\d{1,2})\s*(?:일|\.)?)?)?")
_MD = re.compile(r"(\d{1,2})\s*(?:월|\.)\s*(?:(\d{1,2})\s*(?:일|\.)?)?")


def _side(s, year=None):
    """글 한쪽 → (연, 월, 일) 또는 None. 연도가 없으면 왼쪽 연도를 빌린다."""
    m = _SIDE.search(s)
    if m:
        y = int(m.group(1) or m.group(2) or m.group(3))
        y = y + 2000 if y < 100 else y
        mo, d = (int(x) if x else None for x in m.group(4, 5))
        if mo and not 1 <= mo <= 12:
            mo, d = None, None
        return y, mo, d
    m = _MD.search(s) if year else None
    return (year, int(m.group(1)), int(m.group(2)) if m.group(2) else None) if m and 1 <= int(m.group(1)) <= 12 else None


def _ymd(t, end):
    y, mo, d = t
    mo = mo or (12 if end else 1)
    d = d or (calendar.monthrange(y, mo)[1] if end else 1)
    try:
        return pd.Timestamp(y, mo, d).strftime("%Y-%m-%d")
    except ValueError:
        return None


def biz_period(s):
    """→ (시작일, 종료일, 확인 필요). 여러 기간이 섞인 글은 날짜를 만들지 않고 확인 필요로."""
    if not isinstance(s, str) or not re.search(r"\d", s):
        return None, None, False
    if "/" in s or s.count("~") > 1 or re.search(r"(?:^|\s)\d\.\s*[가-힣]", s):
        return None, None, True
    if "~" in s:
        left, right = s.split("~", 1)
    elif "부터" in s:  # '협약 체결일부터 2026년 12월 31일까지' → 끝만
        left, right = s.split("부터", 1)
    elif "이후" in s:
        left, right = s, ""
    elif "까지" in s:
        left, right = "", s
    else:
        t = _side(s)
        if not t:
            return None, None, False
        if t[2]:  # 날짜 하나만 있으면 시작인지 끝인지 모름
            return None, None, True
        if re.search(r"시행|도입", s):  # '1996년 첫 시행' → 시작만
            return _ymd(t, False), None, False
        return _ymd(t, False), _ymd(t, True), False
    a = _side(left) if left.strip() else None
    b = _side(right, a[0] if a else None) if right.strip() else None
    if not a and not b:
        return None, None, bool(re.search(r"\d{1,2}\s*[.월]", s))  # '~12.31.'처럼 연도 없는 날짜
    return (_ymd(a, False) if a else None), (_ymd(b, True) if b else None), False


def clear_fake_apply_period(df, today):
    """사업 기간(1/1~12/31)을 그대로 적은 가짜 신청 기간을 비우고 확인 사유를 붙인다."""
    s, e = df["aplyYmd_start"], df["aplyYmd_end"]
    # 이미 끝난 사업은 신청 마감일을 남겨 둬야 챗봇이 지난 정책으로 알아본다
    fake = (
        s.notna() & e.notna() & df["bizPrdBgngYmd"].notna() & df["bizPrdEndYmd"].notna()
        & (df["bizPrdEndYmd"].astype(str) >= today.isoformat())
        & s.astype(str).str.endswith("-01-01") & e.astype(str).str.endswith("-12-31")
        & s.eq(df["bizPrdBgngYmd"]) & e.eq(df["bizPrdEndYmd"])
    )
    if fake.any():
        df.loc[fake, ["aplyYmd_start", "aplyYmd_end"]] = None
        add_check(df, fake, "신청 기간 확인")
    return int(fake.sum())


def youthcenter_policy(df, raw):
    sets = {frozenset(z.strip() for z in str(v).split(",") if z.strip()) for v in raw["zipCd"].dropna()}
    nations = [s for s in sets if len({c[:2] for c in s}) >= 15]  # 시도 거의 전부가 들어 있는 묶음 = 전국 대상
    for c, table in CODES.items():
        none = None if c not in CONDITION else ["제한없음"] if c in pp.LISTS["youthcenter_policy"] else "제한없음"  # 목록 칸은 목록으로
        name = (lambda v, t=table, none=none: (
            [t.get(x, x) for x in as_list(v)] if as_list(v) is not None else t.get(v, v) if isinstance(v, str) else none))
        df = put_after(df, c, f"{c}Nm", df[c].map(name))
    df = put_after(df, "zipCd", "zipCdNm", df["zipCd"].map(lambda v: zip_names(v, nations)))
    df = put_after(df, "plcyPvsnMthdCdNm", "cashType", cash_type(df))
    r = df["bizPrdEtcCn"].map(biz_period)
    df["bizPrdBgngYmd"] = df["bizPrdBgngYmd"].fillna(r.str[0])
    df["bizPrdEndYmd"] = df["bizPrdEndYmd"].fillna(r.str[1])
    add_check(df, r.str[2] & df["bizPrdBgngYmd"].isna() & df["bizPrdEndYmd"].isna(), "사업기간 확인")
    n_fake = clear_fake_apply_period(df, datetime.now(timezone(timedelta(hours=9))).date())
    print(f"[youthcenter_policy] 가짜 신청 기간 {n_fake}건 정리")
    df["상시"] = df["aplyPrdSeCd"].astype(str) == "0057002"  # 신청 기준 상시 (사업기간 먼 날짜는 상시 아님)
    return df


# ── 마이홈 공공임대·분양 (같은 처리를 같이) ─────────────────
PHONE = r"(\d{2,4}-\d{3,4}(?:-\d{4})?)"
MODE = r"(수시|(?<!임)상시(?!험)|정례)"  # 공고 이름의 모집 방식 (마이홈·채용 같은 규칙). '임상시험'의 상시는 제외


def myhome(df, flags):
    df["pblancNm"] = df["pblancNm"].str.replace(r"^\s*\[정정공고\]\s*", "", regex=True)  # 정정 여부는 sttusNm에 남아 있음
    df["refrnc"] = df["refrnc"].str.extract(PHONE)[0]
    df = put_after(df, "pblancNm", "recruit_mode", df["pblancNm"].str.extract(MODE)[0])
    df["상시"] = df["상시"] | (df["recruit_mode"] == "상시")  # 이름이 '상시'면 상시 (마감일 칸은 그대로 둠)
    if not flags:  # 분양은 접수 기간 뜻이 달라 확인 표시를 하지 않음
        return df
    days = (pd.to_datetime(df["endDe"]) - pd.to_datetime(df["beginDe"])).dt.days
    add_check(df, (days >= 180) & df["recruit_mode"].isna(), "기간 김-이름 없음")
    add_check(df, (days < 180) & df["recruit_mode"].notna(), "이름 있음-기간 짧음")
    return df


def myhome_rent(df, raw):
    df = myhome(df, flags=True)
    df["totHshldCo"] = df["totHshldCo"].astype("Int64")
    no_amount = df["suplyTyNm"].isin(["매입임대", "전세임대"])  # 집마다·계약 뒤 정해져 공고 단위 금액이 없음 (0원 아님)
    for c in ("rentGtn", "mtRntchrg"):
        df = put_after(df, c, f"{c}_clean", df[c].astype("Int64").mask(no_amount & (df[c] == 0)))
    return df


def myhome_sale(df, raw):
    return myhome(df, flags=False)  # prtpay 0은 '중도금 없음'이라 그대로


# ── 내일배움카드 훈련과정 ───────────────────────────────────
NCS = {"01": "사업관리", "02": "경영.회계.사무", "03": "금융.보험", "04": "교육.자연.사회과학", "05": "법률.경찰.소방.교도.국방",
       "06": "보건.의료", "07": "사회복지.종교", "08": "문화.예술.디자인.방송", "09": "운전.운송", "10": "영업판매", "11": "경비.청소",
       "12": "이용.숙박.여행.오락.스포츠", "13": "음식서비스", "14": "건설", "15": "기계", "16": "재료", "17": "화학.바이오",
       "18": "섬유.의복", "19": "전기.전자", "20": "정보통신", "21": "식품가공", "22": "인쇄.목재.가구.공예", "23": "환경.에너지.안전", "24": "농림어업"}


def tra_months(start, end):
    """훈련 기간(개월, 소수 첫째 자리). 시작일·종료일을 모두 포함한 날수 ÷ 한 달 평균 30.4일"""
    return (((pd.to_datetime(end) - pd.to_datetime(start)).dt.days + 1) / 30.4).round(1)


def work24_training(df, raw):
    df = put_after(df, "traEndDate", "traMonths", tra_months(df["traStartDate"], df["traEndDate"]))
    df = put_after(df, "wkendSe", "wkendNm", df["wkendSe"].map({"1": "주말", "2": "주말·주중 혼합", "3": "주중"}))
    df = put_after(df, "ncsCd", "ncsLclsNm", df["ncsCd"].str[:2].map(NCS))
    df["telNo"] = df["telNo"].mask(df["telNo"].fillna("").str.match(r"^-|.*-$|^[-\s]+$"))  # 1600- 같은 대표번호는 '-'로 끝나지 않음
    for c in ("realMan", "courseMan", "yardMan"):
        df[c] = pd.to_numeric(df[c]).astype("Int64")
    return df


# ── 서울 문화행사 ──────────────────────────────────────────
def seoul_culture(df, raw):
    add_check(df, df["DATE_end"] < df["DATE_start"], "날짜 역전")
    for a, b in (("DATE_start", "STRTDATE"), ("DATE_end", "END_DATE")):
        assert df[a].fillna("").eq(df[b].fillna("")).all(), f"{a}와 {b} 값이 다름"  # 다르면 지우지 않고 멈춘다
    df = df.drop(columns=["STRTDATE", "END_DATE"])
    df["theme_rank"] = df["THEMECODE"].isin(["가족 문화행사", "어린이/청소년 문화행사", "어르신 문화행사"]).astype(int)  # 화면에서 뒤로
    return df


# ── 공공기관 채용 ──────────────────────────────────────────
def public_recruit(df, raw):
    df = put_after(df, "recrutPbancTtl", "recruit_mode", df["recrutPbancTtl"].str.extract(MODE)[0])
    df["상시"] = df["상시"] | (df["recruit_mode"] == "상시")  # '상시모집'·'상시채용' 공고
    return df


STEPS = {f.__name__: f for f in (youthcenter_policy, myhome_rent, myhome_sale, public_recruit, work24_training, seoul_culture)}


# 규칙 자가 점검
assert biz_period("2023년~2027년") == ("2023-01-01", "2027-12-31", False)
assert biz_period("2011년~계속") == ("2011-01-01", None, False)
assert biz_period("26년도 사업은 26.3.16.~26.12.10.까지 진행") == ("2026-03-16", "2026-12-10", False)
assert biz_period("2026. 4. 1. ~ 11. 30.(8개월)") == ("2026-04-01", "2026-11-30", False)
assert biz_period("2025.1월~12월") == ("2025-01-01", "2025-12-31", False)
assert biz_period("2025.1.~2025.12.") == ("2025-01-01", "2025-12-31", False)
assert biz_period("'25.7.1.~ 계속") == ("2025-07-01", None, False)
assert biz_period("2026년") == ("2026-01-01", "2026-12-31", False)
assert biz_period("협약 체결일부터 2026년 12월 31일까지") == (None, "2026-12-31", False)
assert biz_period("2026.07.29.이후 부터 시행") == ("2026-07-29", None, False)
assert biz_period("'20.6월~'25.7월(1단계) / '26~'30(2딘계)") == (None, None, True)
assert biz_period("~12.31.") == (None, None, True) and biz_period("2025년 12월 31일") == (None, None, True)
assert biz_period("상시") == (None, None, False)
assert pd.Series(["정규직 상시 모집", "간호부-임상시험센터 채용", "수시채용"]).str.extract(MODE)[0].fillna("-").tolist() == ["상시", "-", "수시"]
assert tra_months(pd.Series(["2026-01-01", "2026-12-15"]), pd.Series(["2026-06-30", "2026-12-16"])).tolist() == [6.0, 0.1]
assert biz_period("1996년 첫 시행") == ("1996-01-01", None, False)
_all = {*SEOUL_GU, *(f"{p}110" for p in SIDO if p not in ("11", "29", "46")), "26140"}
_n = [_all, _all, _all - {"26140"}, {"27110"}]  # 번호가 빠진 묶음이 섞여 있어도 기준은 _all
assert zip_names(sorted(_all), _n) == ["전국"]
assert "전국" not in zip_names(sorted(_all - {"27110"}), _n) and "대구 전체" not in zip_names(sorted(_all - {"27110"}), _n)
assert "부산 일부" in zip_names(sorted(_all - {"26140"}), _n) and "전국" not in zip_names(sorted(_all - {"11380"}), _n)
assert zip_names(["11380"], _n) == ["서울 은평구"] and zip_names([*SEOUL_GU, "26110"], _n) == ["서울 전체", "부산 일부"]
_d = pd.DataFrame({
    "plcyNm": ["청년수당", "기업 인턴", "월세대출", "문화패스", "학자금 이자지원", "2026 장학금", "채무조정", "청년센터 운영"],
    "plcySprtCn": ["월 50만원 지급", "기업 대상 인건비 지급", "보증", "20만원 상당 문화이용권(카드) 지급", "대출 이자 지원", "학업 부담 완화",
                   "원금 조정", "강의"],
    "plcyExplnCn": [None, None, None, None, None, "연간 300만 원 장학금 지원", None, "청년수당 등 시책사업 추진"],
    "plcyPvsnMthdCd": ["0042006", "0042006", "0042007", "0042010", "0042003", "0042005", "0042013", "0042002"]})
assert cash_type(_d).tolist() == ["현금", "아님", "아님", "현금성", "현금성", "현금", "아님", "아님"], cash_type(_d).tolist()
_f = pd.DataFrame({
    "aplyYmd_start": ["2026-01-01", "2026-01-01", "2027-01-01", None, "2025-01-01"],
    "aplyYmd_end": ["2026-12-31", "2026-12-30", "2027-12-31", None, "2025-12-31"],
    "bizPrdBgngYmd": ["2026-01-01", "2026-01-01", None, "2026-01-01", "2025-01-01"],
    "bizPrdEndYmd": ["2026-12-31", "2026-12-31", None, "2026-12-31", "2025-12-31"],
    "bizPrdEtcCn": [None, None, "2027년", None, None],
    "check_needed": [["jobCd"], None, None, None, None],
})
_fr = _f["bizPrdEtcCn"].map(biz_period)
_f["bizPrdBgngYmd"] = _f["bizPrdBgngYmd"].fillna(_fr.str[0])
_f["bizPrdEndYmd"] = _f["bizPrdEndYmd"].fillna(_fr.str[1])
assert clear_fake_apply_period(_f, date(2026, 12, 31)) == 2
assert pd.isna(_f.loc[0, "aplyYmd_start"]) and pd.isna(_f.loc[0, "aplyYmd_end"]) and _f.loc[0, "bizPrdBgngYmd"] == "2026-01-01"
assert _f.loc[0, "check_needed"] == ["jobCd", "신청 기간 확인"] and _f.loc[1, "aplyYmd_end"] == "2026-12-30"
assert pd.isna(_f.loc[2, "aplyYmd_start"]) and _f.loc[2, "check_needed"] == ["신청 기간 확인"]
assert _f.loc[4, "aplyYmd_start"] == "2025-01-01" and _f.loc[4, "aplyYmd_end"] == "2025-12-31" and _f.loc[4, "check_needed"] is None


def main():
    PREP2.mkdir(parents=True, exist_ok=True)
    raw = bc.load_all()
    for f in sorted(pp.PREP.glob("*.parquet")):
        df = pd.read_parquet(f)
        if f.stem in STEPS:
            df = STEPS[f.stem](df.copy(), raw[f.stem])
        df.to_parquet(PREP2 / f.name, index=False)
        print(f"{f.stem:24s} {len(df):6d}행 {df.shape[1]:3d}칸{'  (2차 처리)' if f.stem in STEPS else ''}")


if __name__ == "__main__":
    main()
