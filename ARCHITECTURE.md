# 구조

## 전체 흐름

```
화면 (청년몽땅 목업 + AI 채팅)
  │  REST
  ▼
Spring 백엔드 ── 로그인·세션, 조건 판정, 값 검사, 저장 (메인 백엔드)
  │  내부 호출                         │
  ▼                                   ▼
Python AI 서버 (FastAPI)            PostgreSQL (AWS RDS + pgvector)
  검색·답변·양식 읽기·초안·비서        공고·정책 데이터, 사용자·대화·알림·문서
  │
  ▼
OpenAI
```

- MCP는 **메일 보내기** 하나에만 쓴다.
- 데이터는 공공 API 5개(출처 6개)에서 받아 `analysis/`에서 정리한 뒤 DB에 넣는다. 크롤링 데이터는 목업 화면용으로만 쓰고 분석·적재하지 않는다.

## 기능 세 가지

| 기능 | 하는 일 |
|---|---|
| 챗봇 (RAG) | 질문에 맞는 공고·정책을 찾아 근거와 함께 답한다 |
| 비서 에이전트 | 대화로 프로필을 받아 등록하고, 지금 신청할 수 있는 혜택을 골라 주고, 나이·취업·입학 같은 변화에 맞춰 메일로 알린다 |
| 문서 쓰레드 | 서류가 필요한 공고(부동산·자기소개서)의 신청 양식을 읽고 초안을 만든다 |

## 비서의 서류 찾기 (예정)

정책 공고에서 사용자가 직접 써야 하는 서류와 빈 양식을 찾아 문서 쓰레드로 넘긴다. 아직 만들기 전이고, 방식만 정했다.

1. 이미 찾아 둔 결과가 DB에 있으면 그대로 쓴다. 같은 공고의 서류는 누가 물어도 같다.
2. 없으면 공고 링크를 requests로 연다. 내용이 비어 있으면 Playwright로 다시 연다.
3. 서류가 없으면 페이지 안의 링크를 따라가거나 Tavily로 검색한다. 무엇을 할지는 AI가 정하고, 횟수는 코드가 제한한다.
4. 찾은 양식이 진짜 빈 양식인지, 같은 사업인지, 올해 것인지 검사한 뒤 넘긴다.
5. 못 찾거나 robots.txt가 막은 주소면 공고 링크를 주고 양식을 올려 달라고 안내한다.

## 폴더

```
analysis/     데이터: 수집 → 정제 → 1차·2차 전처리 → DB 적재, 검토 화면
  collect.py      API 원본 저장 (data/raw)
  build_clean.py  정제 (data/clean)
  preprocess.py   1차 전처리 (data/prep)
  preprocess2.py  2차 전처리 (data/prep2)
  load.py         DB에 넣는 모양 만들기(--export → data/final)·DB 적재
  pipeline.py     위 과정을 한 번에
  schema.sql      ERD 표 20개 생성
  review_app.py   검토 화면 서버 (review_ui.html)
app/          Python 서버 (FastAPI): 채팅, 비서 답하기, 목업 화면 연결
backend/      Spring 서버: 로그인·공고·프로필·비서 API, 로그인 화면(static/login.html)
frontend/ai/  AI 채팅 화면 → /ai/ , 홈의 몽땅 비서(secretary.js)
crawler/      목업 화면(site/)을 만드는 수집·복제 스크립트
data/         데이터 (git 제외, 팀원에게 따로 전달)
site/         원본 사이트 복제본 (git 제외, 자동 생성) → /
```

화면은 Spring에 부탁하고, AI가 필요하면 Spring이 Python에 전달한다. 저장은 Spring만 한다.

## 원칙
- `.env` 키는 서버에서만 읽고 브라우저로 보내지 않는다.
- AI는 초안까지만 만든다. 신청·제출은 사람이 한다.
- `data/`, `site/`는 저장소에 올리지 않는다.
