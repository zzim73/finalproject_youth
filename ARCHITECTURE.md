# 구조

폴더는 **하는 일별로** 맨 위에서 나눈다. 서버는 요청을 받아 넘기기만 하고, AI 로직은 `agents/`, 모델 연결은 `llm/`에 둔다.
아래 "예정" 폴더는 기능을 만들 때 추가한다 (빈 폴더를 미리 만들지 않음).

```
app/                    FastAPI 서버: 요청 받고 그래프 호출만 (얇게)
  main.py               라우터 등록 + 화면 파일 연결
  config.py             경로, .env
  prompts.py            채팅 시스템 프롬프트 (agents/ 생기면 그쪽으로 이동)
  routes/
    chat.py             POST /api/chat  청년 채팅
    proxy.py            로컬에 없는 원본 *.do API → 원본 사이트
    documents.py        (예정) 문서 쓰레드
    partner.py          (예정) 게시 요청 초안
agents/                 (예정) LangGraph
  youth/                청년 스웜: 정책 상담 ⇄ 문서 작성 핸드오프
  partner/              게시 초안 파이프라인: 포스터 판독(VLM) → 추출 → 검증 → 초안
llm/                    (예정) LLM·VLM 연결 한 곳. 모델 이름은 .env
schemas/                (예정) 게시 요청 폼 항목 등 Pydantic 스키마
mcp_server/             (예정) 정책 데이터 검색 도구 (data/ 조회)
frontend/               직접 만드는 화면
  ai/                   청년몽땅 AI 채팅          → /ai/
  partner/              (예정) 게시 요청 + AI 초안 → /partner/
site/                   원본 사이트 복제본 (자동 생성, 직접 수정 X, git 제외) → /
crawler/                crawl.py(수집) · mirror.py(원본 틀·자산) · build_site.py(site/ 생성) · templates/
data/                   수집 데이터 .jsonl/.csv (git 제외), cache/ 는 목록 캐시·로그
```

## 두 가지 AI 흐름

| | 청년용 | 협력업체용 |
|---|---|---|
| 화면 | `frontend/ai/` 채팅 | `frontend/partner/` 게시 요청 |
| 형태 | 대화가 이어짐 | 버튼 한 번 |
| 그래프 | 스웜 + 핸드오프 | 순서가 정해진 파이프라인 |
| 모델 | LLM | VLM + LLM |
| 끝 | 답변, 문서 초안 (제작 문서 탭) | 폼 칸별 초안 → 사람이 확인 후 제출 |

## 원칙
- `.env` 키는 서버(`app/config.py`)에서만 읽고 브라우저로 보내지 않는다.
- AI는 초안까지만 만든다. 제출·게시는 사람이 한다.
- `site/`, `data/`는 원본 사이트에서 온 것이라 저장소에 올리지 않는다.
