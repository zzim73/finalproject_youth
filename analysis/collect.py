"""API 샘플을 원본 그대로 data/raw/<출처>/dt=<날짜>/page_NNN.<json|xml> 에 저장한다.
S3에 올릴 때와 같은 폴더 구조라 나중에 `aws s3 sync data/raw s3://버킷/raw` 한 줄이면 된다.

사용: .venv/bin/python analysis/collect.py [출처 ...]   (생략 시 전체)
"""
import os, sys, time, datetime as dt
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import app.config  # noqa: F401  (.env 로드)

E = os.environ
TODAY = dt.date.today()
RAW = ROOT / "data" / "raw"
DELAY = 0.5


# 청년몽땅이 이미 제공하는 정보를 갱신할 수 있는 API만 둔다 (사기업 채용·부가 데이터 제외)
#   정책(중앙·서울·자치구) → 온통청년 / 청년지원정보: 창업 → K-Startup, 일자리·인턴 → 공공기관 채용, 문화/예술 → 서울 문화행사
#   주거 정책(매입·전세·통합공공임대)의 실제 모집공고 → 마이홈 공공주택 모집공고 (LH보다 주택만·보증금·주소가 있어 교체) / 부트캠프·직업훈련 과정 → 내일배움카드 훈련과정
#   센터 게시글·공지·청년공간·연구자료는 API가 없어 크롤링으로 유지
# 출처: (url, 고정 파라미터, 페이지 파라미터 만드는 함수, 확장자, 최대 페이지, 응답 헤더)
SOURCES = {
    "youthcenter_policy": (
        "https://www.youthcenter.go.kr/go/ythip/getPlcy",
        {"apiKeyNm": E.get("YOUTHCENTER_API_KEY"), "pageSize": 100, "rtnType": "json"},
        lambda p: {"pageNum": p}, "json", 40, None),
    "kstartup": (
        "https://apis.data.go.kr/B552735/kisedKstartupService01/getAnnouncementInformation01",
        {"serviceKey": E.get("DATA_GO_KR_API_KEY"), "perPage": 100, "returnType": "json"},
        lambda p: {"page": p}, "json", 10, None),
    "public_recruit": (
        "https://apis.data.go.kr/1051000/recruitment/list",
        {"serviceKey": E.get("DATA_GO_KR_API_KEY"), "numOfRows": 100, "resultType": "json", "ongoingYn": "Y"},
        lambda p: {"pageNo": p}, "json", 20, None),
    "myhome_rent": (  # 공공임대 모집공고 (행 = 공고×단지)
        "https://apis.data.go.kr/1613000/HWSPR02/rsdtRcritNtcList",
        {"serviceKey": E.get("DATA_GO_KR_API_KEY"), "numOfRows": 100},
        lambda p: {"pageNo": p}, "json", 20, None),
    "myhome_sale": (  # 공공분양 모집공고
        "https://apis.data.go.kr/1613000/HWSPR02/ltRsdtRcritNtcList",
        {"serviceKey": E.get("DATA_GO_KR_API_KEY"), "numOfRows": 100},
        lambda p: {"pageNo": p}, "json", 20, None),
    "work24_training": (
        "https://www.work24.go.kr/cm/openApi/call/hr/callOpenApiSvcInfo310L01.do",
        {"authKey": E.get("WORK24_TRAINING_API_KEY"), "returnType": "JSON", "outType": 1, "pageSize": 100,
         "srchTraStDt": TODAY.strftime("%Y%m%d"), "srchTraEndDt": (TODAY + dt.timedelta(days=90)).strftime("%Y%m%d"),
         "srchTraArea1": "11", "sort": "ASC", "sortCol": "2"},  # 11 = 서울, 앞으로 90일 안에 개강
        lambda p: {"pageNum": p}, "json", 80, None),  # 서울·90일 기준 약 5,700건
    "seoul_culture": (
        None, None, None, "json", 3, None),  # URL에 페이지 범위가 들어가서 아래에서 따로 처리
}


def is_empty(name, text):
    """다음 페이지가 없으면 True."""
    return len(text) < 300 or '"data":[]' in text or '"result":[]' in text \
        or '"youthPolicyList":[]' in text or '"row":[]' in text \
        or '"dsList":[]' in text or '"srchList":[]' in text \
        or ('"response"' in text and '"item"' not in text)


def fetch(name):
    url, params, page_param, ext, max_pages, headers = SOURCES[name]
    out = RAW / name / f"dt={TODAY.isoformat()}"
    out.mkdir(parents=True, exist_ok=True)
    saved = 0
    for p in range(1, max_pages + 1):
        if name == "seoul_culture":
            a = (p - 1) * 1000 + 1
            r = requests.get(f"http://openapi.seoul.go.kr:8088/{E.get('SEOUL_OPEN_API_KEY')}/json/culturalEventInfo/{a}/{a + 999}/", timeout=60)
        else:
            r = requests.get(url, params={**params, **page_param(p)}, headers=headers, timeout=60)
        text = r.text
        if r.status_code != 200 or ("SERVICE_KEY" in text and "ERROR" in text):
            print(f"  [{name}] {r.status_code} 실패: {text[:120]!r}")
            break
        if is_empty(name, text):
            break
        (out / f"page_{p:03d}.{ext}").write_text(text, encoding="utf-8")
        saved += 1
        time.sleep(DELAY)
    print(f"[{name}] {saved}페이지 저장 → {out.relative_to(ROOT)}")


if __name__ == "__main__":
    for n in (sys.argv[1:] or SOURCES):
        try:
            fetch(n)
        except requests.RequestException as e:
            print(f"[{n}] 요청 오류: {type(e).__name__}")
