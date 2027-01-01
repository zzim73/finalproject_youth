# 청년 몽땅 정보통 AI 비서 프로젝트

서울시 「청년 몽땅 정보통」(youth.seoul.go.kr)의 공개 화면과 데이터를 로컬로 옮겨, 그 위에 대화형 AI 비서를 붙이는 시연 프로젝트.
출처: 청년 몽땅 정보통(youth.seoul.go.kr). 교육용 시연 목적이며 외부에 공개 배포하지 않는다.

## 폴더 구조

자세한 역할과 앞으로 추가할 폴더는 [ARCHITECTURE.md](ARCHITECTURE.md) 참고.

```
analysis/     ★ 데이터 수집·전처리·DB 적재·검토 화면
app/          FastAPI 서버 (main.py, routes/)
backend/      Spring 서버 (로그인·공고·프로필·비서 API, 로그인 화면)
frontend/ai/  ★ 청년몽땅 AI 채팅 화면 (직접 수정하는 곳)  → /ai/
crawler/      목업 화면용 수집·복제 스크립트 + templates/
data/         데이터                (git 제외, 팀원에게 따로 받기)
site/         원본 사이트 복제본    (git 제외, build_site.py 로 생성) → /
```

## 실행

```bash
python3 -m venv --prompt youth .venv       # 처음 한 번 (켜면 (youth) 표시)
source .venv/bin/activate                  # 가상환경 켜기
pip install -r requirements.txt            # 패키지 설치
playwright install --only-shell chromium   # 서류 찾기용 브라우저 (처음 한 번)
# 받은 data/ 폴더를 프로젝트 루트에 넣고
.venv/bin/python crawler/mirror.py         # 원본 CSS·이미지 → site/resource/ (처음 한 번)
.venv/bin/python crawler/build_site.py     # data/ + templates → site/
.venv/bin/uvicorn app.main:app --port 8000 --reload   # http://localhost:8000 , 채팅: /ai/
```

`cp .env.example .env` 후 `OPENAI_API_KEY`, `OPENAI_MODEL`을 채운다. 데이터 수집·적재에는 API 키들과 `DATABASE_URL`도 필요하다.

Spring 서버는 다른 터미널에서 켠다. 로그인과 홈의 몽땅 비서는 두 서버가 모두 켜져 있어야 된다.

```bash
cd backend && ./gradlew bootRun                         # http://localhost:8080 , 로그인: /login.html
```

- JDK 21이 필요하다. `.env`에 `DB_URL`, `DB_USERNAME`, `DB_PASSWORD`, `AI_INTERNAL_KEY`를 채운다.
- DB(AWS RDS)는 등록된 IP에서만 연결된다. 시간 초과가 나면 IP 등록부터 확인한다.
- 화면은 `localhost`로 연다 (`127.0.0.1`로 열면 로그인이 안 이어진다).
- 예전에 만든 `site/`가 있으면 `build_site.py`를 다시 돌려야 홈에 비서와 새 로그인 연결이 나온다.
- 시험: `cd backend && ./gradlew test` (공용 DB에 연결하고, 시험이 끝나면 되돌린다)

서류 찾기는 홈의 비서 채팅창에서 “청년 월세 지원 신청서 찾아줘”처럼 말하면 된다. 정책 번호로 따로 돌려 볼 수도 있다 (`.env`에 `OPENAI_API_KEY`, `OPENAI_MODEL`, `TAVILY_API_KEY`, `DATABASE_URL` 필요).

```bash
.venv/bin/python -m app.docs.graph 20260929005400113652   # 필요한 서류와 양식이 나온다
.venv/bin/python -m unittest discover tests                # 시험 (인터넷·DB 없이)
```

마감 알림 메일은 서류를 만들던 공고가 3일 안에 마감될 때, 새 공고 메일은 관심 분야에 새로 올라오거나 다시 열린 공고를 메일 알림을 켠 회원에게 보낸다. MCP 도구(`app/mail/server.py`)가 Gmail로 보낸다 (`.env`에 `GMAIL_ADDRESS`, `GMAIL_APP_PASSWORD`, `MAIL_TO`, `DATABASE_URL` 필요).

```bash
.venv/bin/python -m app.mail.news                         # 새 공고 메일: 보내지 않고 보기만
.venv/bin/python -m app.mail.news --send                  # 새 공고 메일 보내기
.venv/bin/python -m app.mail.remind                       # 마감 알림: 보내지 않고 보기만
.venv/bin/python -m app.mail.remind --send                # 마감 알림 보내기 (MAIL_TO에 적은 시험 주소로)
.venv/bin/python -m app.mail.remind --send --thread 1     # 마감이 멀어도 서류 1번으로 한 통 (시연용)
```

데이터를 새로 모을 때만: `.venv/bin/python crawler/crawl.py` (약 1시간, 중단 후 재실행 시 이어받기)

## 데이터 처리 (`analysis/`)

서비스에 쓰는 데이터는 공공 API 5개(출처 6개)다. 크롤링 데이터는 목업 화면에만 쓴다.

| 출처 | DB 표 |
|---|---|
| 온통청년 청년정책 | policy |
| 공공기관 채용정보 | recruit |
| 고용24 내일배움카드 훈련과정 | training |
| 서울 문화행사 | culture_event |
| 마이홈 공공임대 / 공공분양 | housing_rent / housing_sale |

모든 공고는 공통 목록 `item`에 한 줄씩 들어가고, 상세 표와 `item_id`로 이어진다.

온통청년에 없는 현금 지원은 보조금24에서 사람이 공고를 확인하고 골라 `data/gov24_policy.csv`에 둔다(저장소에는 없음, 따로 전달). `load.py`가 온통청년 정책과 같이 `policy`에 넣고, 이 파일이 없으면 멈춘다. 번호는 `보조금24 수정일 8자리 + 서비스ID`, 목록 칸은 `|`로 나눈다.

```bash
.venv/bin/python analysis/daily.py               # 매일 업데이트 미리보기 (수집·전처리·DB 비교, DB에 안 씀)
.venv/bin/python analysis/daily.py --apply       # 매일 업데이트 실행 (DB 적재 + pay_to + 새 공고·마감 알림 메일, --no-collect로 수집 생략 가능)
.venv/bin/python analysis/pipeline.py            # API 수집 → 정제 → 1차 → 2차 → data/final (DB 넣을 모양)
.venv/bin/python analysis/load.py                # data 를 DB에 넣고, 새 현금 정책은 AI가 누가 받는지 적기 (.env 의 DATABASE_URL, OPENAI_API_KEY)
.venv/bin/python -m uvicorn review_app:app --app-dir analysis --port 8100   # 검토 화면 http://localhost:8100
```

검토 화면에서는 원본 → 1차 → 2차 → 최종(DB 모양)을 단계별로 보고, 행마다 유지·가리기·제외를 고를 수 있다.

## 크롤링 데이터 (`data/`, 목업 화면용)

| 파일 | 원본 메뉴 | 비고 |
|---|---|---|
| seoul_policy / gu_policy | 서울시 정책 / 자치구 정책 | 사업개요·신청자격·신청방법 항목별 |
| central_policy | 중앙정부 정책 | 같은 항목 구조 (타지역 정책은 서울 기준이라 제외) |
| support_info | 청년지원정보 (최신 1000건) | 분류, 신청기간, 대상, 담당기관, 모집현황, 본문 |
| notice / research / space | 공지사항 / 청년 연구자료 / 청년공간 | |
| content_pages.json | 사용설명, 고민타파, 청년기본법, 조례 등 | 고정 안내 페이지 |
| evidence_ai_page.html | 현재 '청년몽땅 AI' 화면 원본 | 문제 정의 근거 |

각 데이터는 `.jsonl`(1줄 1건, 본문 HTML 포함)과 `.csv`(엑셀용)로 저장된다.

## 원본 복제 화면 (`site/`)
- `crawler/templates/`의 원본 HTML에서 목록 항목·상세 표·페이지 번호만 수집 데이터로 바꿔 끼운다.
- 상세를 아직 수집하지 못한 항목은 원본 사이트로 연결된다.
- 퀵메뉴 '청년몽땅 AI'는 `/ai/` 채팅 화면으로 연결된다.
