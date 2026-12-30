-- 챗봇 검색용 벡터 칸(chunk.embedding)에 필요
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE users (
  user_id BIGSERIAL PRIMARY KEY,
  email VARCHAR(255) NOT NULL UNIQUE,
  nickname VARCHAR(50),
  password_hash VARCHAR(255),
  role VARCHAR(20) NOT NULL DEFAULT 'USER',
  status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  last_login_at TIMESTAMPTZ,
  deleted_at TIMESTAMPTZ
);
COMMENT ON TABLE users IS '회원';
COMMENT ON COLUMN users.user_id IS '회원 번호';
COMMENT ON COLUMN users.email IS '이메일 (알림 받을 주소)';
COMMENT ON COLUMN users.nickname IS '표시 이름';
COMMENT ON COLUMN users.password_hash IS '이메일 가입 시 암호화한 비밀번호, 소셜만 쓰면 빈 값';
COMMENT ON COLUMN users.role IS 'USER / ADMIN';
COMMENT ON COLUMN users.status IS 'ACTIVE / DELETED';
COMMENT ON COLUMN users.created_at IS '가입 시각';
COMMENT ON COLUMN users.last_login_at IS '마지막 로그인';
COMMENT ON COLUMN users.deleted_at IS '탈퇴 시각';

CREATE TABLE user_oauth (
  oauth_id BIGSERIAL PRIMARY KEY,
  user_id BIGINT NOT NULL REFERENCES users(user_id),
  provider VARCHAR(20) NOT NULL,
  provider_user_id VARCHAR(255) NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
,
  UNIQUE (provider, provider_user_id)
);
COMMENT ON TABLE user_oauth IS '소셜 로그인 연결 (회원 1명이 여러 개 가능)';
COMMENT ON COLUMN user_oauth.user_id IS '회원';
COMMENT ON COLUMN user_oauth.provider IS 'KAKAO / GOOGLE / NAVER';
COMMENT ON COLUMN user_oauth.provider_user_id IS '소셜 쪽 회원 번호';

CREATE TABLE user_profile (
  user_id BIGINT PRIMARY KEY REFERENCES users(user_id),
  birth_date DATE,
  region_sido VARCHAR(20),
  region_gu VARCHAR(20),
  job_status VARCHAR(20),
  school_status VARCHAR(20),
  major VARCHAR(20),
  special_conditions TEXT[],
  annual_income BIGINT,
  marital_status VARCHAR(10),
  interests TEXT[],
  email_alert BOOLEAN NOT NULL DEFAULT true,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  gender VARCHAR(10),
  military_status VARCHAR(20),
  school_type VARCHAR(20),
  has_work_history BOOLEAN,
  career_months INT
);
COMMENT ON TABLE user_profile IS '프로필 (비서가 대화로 받아 저장, 값은 공공데이터와 같은 한글)';
COMMENT ON COLUMN user_profile.user_id IS '회원';
COMMENT ON COLUMN user_profile.birth_date IS '생년월일 (나이 계산)';
COMMENT ON COLUMN user_profile.region_sido IS '거주 시도';
COMMENT ON COLUMN user_profile.region_gu IS '거주 구';
COMMENT ON COLUMN user_profile.job_status IS '취업상태 (예: 미취업자)';
COMMENT ON COLUMN user_profile.school_status IS '학력 (예: 대학 재학)';
COMMENT ON COLUMN user_profile.major IS '전공 계열';
COMMENT ON COLUMN user_profile.special_conditions IS '[목록] 특화 조건 (예: 기초생활수급자)';
COMMENT ON COLUMN user_profile.annual_income IS '연소득 (원)';
COMMENT ON COLUMN user_profile.marital_status IS '결혼 여부';
COMMENT ON COLUMN user_profile.interests IS '[목록] 관심 분야';
COMMENT ON COLUMN user_profile.email_alert IS '메일 알림 받기';
COMMENT ON COLUMN user_profile.gender IS '성별 (남성 / 여성)';
COMMENT ON COLUMN user_profile.military_status IS '병역 상태 (해당 없음 / 입대 전 / 복무 중 / 전역 / 면제)';
COMMENT ON COLUMN user_profile.school_type IS '학교 종류 (고등학교 / 전문대 / 일반대 / 대학원 / 해당 없음)';
COMMENT ON COLUMN user_profile.has_work_history IS '취업 이력 여부';
COMMENT ON COLUMN user_profile.career_months IS '경력 개월 수';

CREATE TABLE item (
  item_id VARCHAR(80) PRIMARY KEY,
  source VARCHAR(20) NOT NULL,
  category VARCHAR(20) NOT NULL,
  title TEXT NOT NULL,
  org TEXT,
  summary TEXT,
  region_sido TEXT[],
  region_gu TEXT[],
  age_min INT,
  age_max INT,
  apply_start DATE,
  apply_end DATE,
  always_open BOOLEAN NOT NULL DEFAULT false,
  cash_type VARCHAR(10),
  url TEXT,
  tags TEXT[],
  is_active BOOLEAN NOT NULL DEFAULT true,
  content_hash VARCHAR(64),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
COMMENT ON TABLE item IS '공공데이터 공통 목록 (알림·챗봇·화면 목록이 보는 표)';
COMMENT ON COLUMN item.item_id IS '출처:원래 키 (예: policy:2026...)';
COMMENT ON COLUMN item.source IS 'policy / recruit / training / culture / housing_rent / housing_sale';
COMMENT ON COLUMN item.category IS '정책·일자리·교육훈련·문화·주거';
COMMENT ON COLUMN item.title IS '제목';
COMMENT ON COLUMN item.org IS '기관';
COMMENT ON COLUMN item.summary IS '요약';
COMMENT ON COLUMN item.region_sido IS '[목록] 대상 시도 (전국이면 {전국})';
COMMENT ON COLUMN item.region_gu IS '[목록] 대상 구';
COMMENT ON COLUMN item.age_min IS '최소 나이 (정책만)';
COMMENT ON COLUMN item.age_max IS '최대 나이 (정책만)';
COMMENT ON COLUMN item.apply_start IS '신청·접수·행사 시작일';
COMMENT ON COLUMN item.apply_end IS '신청·접수·행사 마감일';
COMMENT ON COLUMN item.always_open IS '상시 신청';
COMMENT ON COLUMN item.cash_type IS '지원금 종류: 현금 / 현금성 / 아님 (정책만)';
COMMENT ON COLUMN item.url IS '대표 링크';
COMMENT ON COLUMN item.tags IS '[목록] 분류·키워드';
COMMENT ON COLUMN item.is_active IS '이번 수집에 없으면 false';
COMMENT ON COLUMN item.content_hash IS '내용이 바뀌었는지 확인';

CREATE TABLE policy (
  item_id VARCHAR(80) PRIMARY KEY REFERENCES item(item_id),
  plcy_no TEXT,
  plcy_nm TEXT,
  plcy_expln_cn TEXT,
  lclsf_nm TEXT[],
  mclsf_nm TEXT[],
  plcy_kywd_nm TEXT[],
  sprvsn_inst_cd_nm TEXT,
  last_mdfcn_dt DATE,
  plcy_sprt_cn TEXT,
  plcy_pvsn_mthd_cd_nm TEXT,
  cash_type TEXT,
  sprt_scl_cnt BIGINT,
  aply_prd_se_cd_nm TEXT,
  aply_ymd_start DATE,
  aply_ymd_end DATE,
  plcy_aply_mthd_cn TEXT,
  srng_mthd_cn TEXT,
  sbmsn_dcmnt_cn TEXT,
  aply_url_addr TEXT,
  ref_url_addr1 TEXT,
  ref_url_addr2 TEXT,
  biz_prd_bgng_ymd DATE,
  biz_prd_end_ymd DATE,
  biz_prd_etc_cn TEXT,
  sprt_trgt_min_age BIGINT,
  sprt_trgt_max_age BIGINT,
  mrg_stts_cd_nm TEXT,
  earn_cnd_se_cd_nm TEXT,
  earn_min_amt BIGINT,
  earn_max_amt BIGINT,
  earn_etc_cn TEXT,
  plcy_major_cd_nm TEXT[],
  job_cd_nm TEXT[],
  school_cd_nm TEXT[],
  sbiz_cd_nm TEXT[],
  zip_cd_nm TEXT[],
  add_aply_qlfc_cnd_cn TEXT,
  ptcp_prp_trgt_cn TEXT,
  etc_mttr_cn TEXT,
  pay_to TEXT,
  pay_amount TEXT
);
COMMENT ON TABLE policy IS '온통청년 정책';
COMMENT ON COLUMN policy.item_id IS '공통 목록 번호';
COMMENT ON COLUMN policy.plcy_no IS '정책번호';
COMMENT ON COLUMN policy.plcy_nm IS '정책명';
COMMENT ON COLUMN policy.plcy_expln_cn IS '정책 설명';
COMMENT ON COLUMN policy.lclsf_nm IS '[목록] 정책 대분류';
COMMENT ON COLUMN policy.mclsf_nm IS '[목록] 정책 중분류';
COMMENT ON COLUMN policy.plcy_kywd_nm IS '[목록] 정책 키워드';
COMMENT ON COLUMN policy.sprvsn_inst_cd_nm IS '주관기관명';
COMMENT ON COLUMN policy.last_mdfcn_dt IS '최종 수정일시';
COMMENT ON COLUMN policy.plcy_sprt_cn IS '지원 내용';
COMMENT ON COLUMN policy.plcy_pvsn_mthd_cd_nm IS '정책 제공방법';
COMMENT ON COLUMN policy.cash_type IS '지원금 종류 (현금: 통장 입금 / 현금성: 이용권·할인·이자 대신 납부 / 아님: 대출·보증·교육 등)';
COMMENT ON COLUMN policy.pay_to IS '누가 돈을 받나: 개인 / 학생 / 사업자 / 특별 / 안 받음. AI가 글을 읽고 적음(pay_to.py), 빈칸은 아직 안 읽음';
COMMENT ON COLUMN policy.pay_amount IS '얼마를 받나 (예: 월 20만원씩 최대 12개월). AI가 글을 읽고 적음(pay_to.py), 빈 글은 공고에 금액이 없음';
COMMENT ON COLUMN policy.sprt_scl_cnt IS '지원 규모 (인원·건수)';
COMMENT ON COLUMN policy.aply_prd_se_cd_nm IS '신청기간 구분';
COMMENT ON COLUMN policy.aply_ymd_start IS '신청 기간 시작일';
COMMENT ON COLUMN policy.aply_ymd_end IS '신청 기간 종료일';
COMMENT ON COLUMN policy.plcy_aply_mthd_cn IS '신청 방법';
COMMENT ON COLUMN policy.srng_mthd_cn IS '심사 방법';
COMMENT ON COLUMN policy.sbmsn_dcmnt_cn IS '제출 서류';
COMMENT ON COLUMN policy.aply_url_addr IS '신청 사이트';
COMMENT ON COLUMN policy.ref_url_addr1 IS '참고 사이트 1';
COMMENT ON COLUMN policy.ref_url_addr2 IS '참고 사이트 2';
COMMENT ON COLUMN policy.biz_prd_bgng_ymd IS '사업 시작일';
COMMENT ON COLUMN policy.biz_prd_end_ymd IS '사업 종료일';
COMMENT ON COLUMN policy.biz_prd_etc_cn IS '사업기간 기타 (연중 등)';
COMMENT ON COLUMN policy.sprt_trgt_min_age IS '지원대상 최소 나이';
COMMENT ON COLUMN policy.sprt_trgt_max_age IS '지원대상 최대 나이';
COMMENT ON COLUMN policy.mrg_stts_cd_nm IS '결혼 상태 조건';
COMMENT ON COLUMN policy.earn_cnd_se_cd_nm IS '소득 조건 구분';
COMMENT ON COLUMN policy.earn_min_amt IS '소득 최소 금액';
COMMENT ON COLUMN policy.earn_max_amt IS '소득 최대 금액';
COMMENT ON COLUMN policy.earn_etc_cn IS '소득 조건 기타';
COMMENT ON COLUMN policy.plcy_major_cd_nm IS '[목록] 전공 요건';
COMMENT ON COLUMN policy.job_cd_nm IS '[목록] 취업상태 요건';
COMMENT ON COLUMN policy.school_cd_nm IS '[목록] 학력 요건';
COMMENT ON COLUMN policy.sbiz_cd_nm IS '[목록] 특화분야 요건';
COMMENT ON COLUMN policy.zip_cd_nm IS '[목록] 대상 거주지역';
COMMENT ON COLUMN policy.add_aply_qlfc_cnd_cn IS '추가 신청자격 조건';
COMMENT ON COLUMN policy.ptcp_prp_trgt_cn IS '참여 제한 대상';
COMMENT ON COLUMN policy.etc_mttr_cn IS '기타 사항';

CREATE TABLE recruit (
  item_id VARCHAR(80) PRIMARY KEY REFERENCES item(item_id),
  recrut_pblnt_sn BIGINT,
  recrut_pbanc_ttl TEXT,
  inst_nm TEXT,
  pbanc_bgng_ymd DATE,
  pbanc_end_ymd DATE,
  ncs_cd_nm_lst TEXT[],
  hire_type_nm_lst TEXT[],
  recrut_se_nm TEXT,
  work_rgn_nm_lst TEXT[],
  acbg_cond_nm_lst TEXT[],
  recrut_nope BIGINT,
  replmpr_yn TEXT,
  aply_qlfc_cn TEXT,
  disqlfc_rsn TEXT,
  pref_cond_cn TEXT,
  pref_cn TEXT,
  scrnprcdr_mthd_expln TEXT,
  src_url TEXT
);
COMMENT ON TABLE recruit IS '공공기관 채용';
COMMENT ON COLUMN recruit.item_id IS '공통 목록 번호';
COMMENT ON COLUMN recruit.recrut_pblnt_sn IS '채용공고 번호';
COMMENT ON COLUMN recruit.recrut_pbanc_ttl IS '채용공고 제목';
COMMENT ON COLUMN recruit.inst_nm IS '기관명';
COMMENT ON COLUMN recruit.pbanc_bgng_ymd IS '공고 시작일';
COMMENT ON COLUMN recruit.pbanc_end_ymd IS '공고 마감일';
COMMENT ON COLUMN recruit.ncs_cd_nm_lst IS '[목록] NCS 직무분류';
COMMENT ON COLUMN recruit.hire_type_nm_lst IS '[목록] 고용형태 (정규직·청년인턴 등)';
COMMENT ON COLUMN recruit.recrut_se_nm IS '채용구분 (신입·경력)';
COMMENT ON COLUMN recruit.work_rgn_nm_lst IS '[목록] 근무지역';
COMMENT ON COLUMN recruit.acbg_cond_nm_lst IS '[목록] 학력 조건';
COMMENT ON COLUMN recruit.recrut_nope IS '채용 인원';
COMMENT ON COLUMN recruit.replmpr_yn IS '대체인력 채용 여부';
COMMENT ON COLUMN recruit.aply_qlfc_cn IS '지원 자격';
COMMENT ON COLUMN recruit.disqlfc_rsn IS '결격 사유';
COMMENT ON COLUMN recruit.pref_cond_cn IS '우대 조건';
COMMENT ON COLUMN recruit.pref_cn IS '우대 내용 (가점 등)';
COMMENT ON COLUMN recruit.scrnprcdr_mthd_expln IS '전형 절차·방법';
COMMENT ON COLUMN recruit.src_url IS '원문 공고 링크';

CREATE TABLE training (
  item_id VARCHAR(80) PRIMARY KEY REFERENCES item(item_id),
  trpr_id TEXT,
  trpr_degr BIGINT,
  title TEXT,
  sub_title TEXT,
  tra_start_date DATE,
  tra_end_date DATE,
  tra_months DOUBLE PRECISION,
  ncs_lcls_nm TEXT,
  train_target TEXT,
  wkend_nm TEXT,
  course_man BIGINT,
  real_man BIGINT,
  yard_man BIGINT,
  address TEXT,
  tel_no TEXT,
  certificate TEXT[],
  title_link TEXT,
  sub_title_link TEXT
);
COMMENT ON TABLE training IS '내일배움카드 훈련과정 (회차별)';
COMMENT ON COLUMN training.item_id IS '공통 목록 번호';
COMMENT ON COLUMN training.trpr_id IS '훈련과정 ID';
COMMENT ON COLUMN training.trpr_degr IS '훈련과정 회차';
COMMENT ON COLUMN training.title IS '훈련과정명';
COMMENT ON COLUMN training.sub_title IS '훈련기관명';
COMMENT ON COLUMN training.tra_start_date IS '훈련 시작일';
COMMENT ON COLUMN training.tra_end_date IS '훈련 종료일';
COMMENT ON COLUMN training.tra_months IS '훈련 기간 (개월, 30.4일 = 1개월)';
COMMENT ON COLUMN training.ncs_lcls_nm IS 'NCS 대분류';
COMMENT ON COLUMN training.train_target IS '훈련 유형 (내일배움카드·K-디지털 등)';
COMMENT ON COLUMN training.wkend_nm IS '주말·주중 구분';
COMMENT ON COLUMN training.course_man IS '정부지원 기준 훈련비 (원)';
COMMENT ON COLUMN training.real_man IS '실제훈련비, 정가 (원)';
COMMENT ON COLUMN training.yard_man IS '정원';
COMMENT ON COLUMN training.address IS '훈련기관 주소';
COMMENT ON COLUMN training.tel_no IS '훈련기관 전화번호';
COMMENT ON COLUMN training.certificate IS '[목록] 관련 자격증';
COMMENT ON COLUMN training.title_link IS '훈련과정 상세 링크';
COMMENT ON COLUMN training.sub_title_link IS '훈련기관 상세 링크';

CREATE TABLE culture_event (
  item_id VARCHAR(80) PRIMARY KEY REFERENCES item(item_id),
  source_key TEXT,
  title TEXT,
  codename TEXT,
  themecode TEXT,
  org_name TEXT,
  guname TEXT,
  place TEXT,
  date_start DATE,
  date_end DATE,
  pro_time TEXT,
  use_trgt TEXT,
  is_free TEXT,
  use_fee TEXT,
  program TEXT,
  etc_desc TEXT,
  inquiry TEXT,
  lat DOUBLE PRECISION,
  lot DOUBLE PRECISION,
  main_img TEXT,
  hmpg_addr TEXT,
  org_link TEXT
);
COMMENT ON TABLE culture_event IS '서울 문화행사';
COMMENT ON COLUMN culture_event.item_id IS '공통 목록 번호';
COMMENT ON COLUMN culture_event.source_key IS '원본 행 구분값';
COMMENT ON COLUMN culture_event.title IS '행사명';
COMMENT ON COLUMN culture_event.codename IS '분류 (공연·전시 등)';
COMMENT ON COLUMN culture_event.themecode IS '테마 분류';
COMMENT ON COLUMN culture_event.org_name IS '기관명';
COMMENT ON COLUMN culture_event.guname IS '자치구';
COMMENT ON COLUMN culture_event.place IS '장소';
COMMENT ON COLUMN culture_event.date_start IS '행사 기간 시작일';
COMMENT ON COLUMN culture_event.date_end IS '행사 기간 종료일';
COMMENT ON COLUMN culture_event.pro_time IS '공연 시간';
COMMENT ON COLUMN culture_event.use_trgt IS '이용 대상';
COMMENT ON COLUMN culture_event.is_free IS '유료/무료';
COMMENT ON COLUMN culture_event.use_fee IS '이용 요금';
COMMENT ON COLUMN culture_event.program IS '프로그램 소개';
COMMENT ON COLUMN culture_event.etc_desc IS '기타 내용';
COMMENT ON COLUMN culture_event.inquiry IS '문의처';
COMMENT ON COLUMN culture_event.lat IS '위도';
COMMENT ON COLUMN culture_event.lot IS '경도';
COMMENT ON COLUMN culture_event.main_img IS '대표 이미지';
COMMENT ON COLUMN culture_event.hmpg_addr IS '문화포털 상세 링크';
COMMENT ON COLUMN culture_event.org_link IS '주최측 링크';

CREATE TABLE housing_rent (
  item_id VARCHAR(80) PRIMARY KEY REFERENCES item(item_id),
  source_key TEXT,
  pblanc_id TEXT,
  house_sn BIGINT,
  pblanc_nm TEXT,
  sttus_nm TEXT,
  suply_instt_nm TEXT,
  house_ty_nm TEXT,
  recruit_mode TEXT,
  hsmp_nm TEXT,
  brtc_nm TEXT,
  signgu_nm TEXT,
  full_adres TEXT,
  sum_suply_co BIGINT,
  rcrit_pblanc_de DATE,
  begin_de DATE,
  end_de DATE,
  przwner_presnatn_de DATE,
  refrnc TEXT,
  url TEXT,
  pc_url TEXT,
  mobile_url TEXT,
  suply_ty_nm TEXT,
  rent_gtn_clean BIGINT,
  mt_rntchrg_clean BIGINT
);
COMMENT ON TABLE housing_rent IS '마이홈 공공임대 공고';
COMMENT ON COLUMN housing_rent.item_id IS '공통 목록 번호';
COMMENT ON COLUMN housing_rent.source_key IS '원본 행 구분값';
COMMENT ON COLUMN housing_rent.pblanc_id IS '공고 ID';
COMMENT ON COLUMN housing_rent.house_sn IS '단지 순번 (공고 안 단지 구분)';
COMMENT ON COLUMN housing_rent.pblanc_nm IS '공고명';
COMMENT ON COLUMN housing_rent.sttus_nm IS '공고 상태 (일반·정정공고)';
COMMENT ON COLUMN housing_rent.suply_instt_nm IS '공급기관 (LH·지방공사)';
COMMENT ON COLUMN housing_rent.house_ty_nm IS '주택 유형 (아파트·다가구 등)';
COMMENT ON COLUMN housing_rent.recruit_mode IS '모집 방식 (공고명의 수시·상시·정례)';
COMMENT ON COLUMN housing_rent.hsmp_nm IS '단지명';
COMMENT ON COLUMN housing_rent.brtc_nm IS '시·도';
COMMENT ON COLUMN housing_rent.signgu_nm IS '시·군·구';
COMMENT ON COLUMN housing_rent.full_adres IS '전체 주소';
COMMENT ON COLUMN housing_rent.sum_suply_co IS '공급 호수 합계';
COMMENT ON COLUMN housing_rent.rcrit_pblanc_de IS '모집 공고일';
COMMENT ON COLUMN housing_rent.begin_de IS '접수 시작일';
COMMENT ON COLUMN housing_rent.end_de IS '접수 마감일';
COMMENT ON COLUMN housing_rent.przwner_presnatn_de IS '당첨자 발표일';
COMMENT ON COLUMN housing_rent.refrnc IS '문의처';
COMMENT ON COLUMN housing_rent.url IS '공급기관 공고 링크';
COMMENT ON COLUMN housing_rent.pc_url IS '마이홈 공고 링크';
COMMENT ON COLUMN housing_rent.mobile_url IS '마이홈 공고 링크 (모바일)';
COMMENT ON COLUMN housing_rent.suply_ty_nm IS '공급 유형 (매입·전세·행복주택 등)';
COMMENT ON COLUMN housing_rent.rent_gtn_clean IS '임대보증금 (원, 매입·전세임대의 0은 빈 칸)';
COMMENT ON COLUMN housing_rent.mt_rntchrg_clean IS '월 임대료 (원, 매입·전세임대의 0은 빈 칸)';

CREATE TABLE housing_sale (
  item_id VARCHAR(80) PRIMARY KEY REFERENCES item(item_id),
  source_key TEXT,
  pblanc_id TEXT,
  house_sn BIGINT,
  pblanc_nm TEXT,
  sttus_nm TEXT,
  suply_instt_nm TEXT,
  house_ty_nm TEXT,
  recruit_mode TEXT,
  hsmp_nm TEXT,
  brtc_nm TEXT,
  signgu_nm TEXT,
  full_adres TEXT,
  sum_suply_co BIGINT,
  rcrit_pblanc_de DATE,
  begin_de DATE,
  end_de DATE,
  przwner_presnatn_de DATE,
  refrnc TEXT,
  url TEXT,
  pc_url TEXT,
  mobile_url TEXT,
  enty BIGINT,
  prtpay BIGINT,
  surlus BIGINT
);
COMMENT ON TABLE housing_sale IS '마이홈 공공분양 공고';
COMMENT ON COLUMN housing_sale.item_id IS '공통 목록 번호';
COMMENT ON COLUMN housing_sale.source_key IS '원본 행 구분값';
COMMENT ON COLUMN housing_sale.pblanc_id IS '공고 ID';
COMMENT ON COLUMN housing_sale.house_sn IS '단지 순번 (공고 안 단지 구분)';
COMMENT ON COLUMN housing_sale.pblanc_nm IS '공고명';
COMMENT ON COLUMN housing_sale.sttus_nm IS '공고 상태 (일반·정정공고)';
COMMENT ON COLUMN housing_sale.suply_instt_nm IS '공급기관 (LH·지방공사)';
COMMENT ON COLUMN housing_sale.house_ty_nm IS '주택 유형 (아파트·다가구 등)';
COMMENT ON COLUMN housing_sale.recruit_mode IS '모집 방식 (공고명의 수시·상시·정례)';
COMMENT ON COLUMN housing_sale.hsmp_nm IS '단지명';
COMMENT ON COLUMN housing_sale.brtc_nm IS '시·도';
COMMENT ON COLUMN housing_sale.signgu_nm IS '시·군·구';
COMMENT ON COLUMN housing_sale.full_adres IS '전체 주소';
COMMENT ON COLUMN housing_sale.sum_suply_co IS '공급 호수 합계';
COMMENT ON COLUMN housing_sale.rcrit_pblanc_de IS '모집 공고일';
COMMENT ON COLUMN housing_sale.begin_de IS '접수 시작일';
COMMENT ON COLUMN housing_sale.end_de IS '접수 마감일';
COMMENT ON COLUMN housing_sale.przwner_presnatn_de IS '당첨자 발표일';
COMMENT ON COLUMN housing_sale.refrnc IS '문의처';
COMMENT ON COLUMN housing_sale.url IS '공급기관 공고 링크';
COMMENT ON COLUMN housing_sale.pc_url IS '마이홈 공고 링크';
COMMENT ON COLUMN housing_sale.mobile_url IS '마이홈 공고 링크 (모바일)';
COMMENT ON COLUMN housing_sale.enty IS '계약금 (원)';
COMMENT ON COLUMN housing_sale.prtpay IS '중도금 (원)';
COMMENT ON COLUMN housing_sale.surlus IS '잔금 (원)';

CREATE TABLE chunk (
  chunk_id BIGSERIAL PRIMARY KEY,
  item_id VARCHAR(80) NOT NULL REFERENCES item(item_id),
  field VARCHAR(40),
  content TEXT NOT NULL,
  embedding VECTOR(1024),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  doc_id VARCHAR(80) NOT NULL,
  model VARCHAR(100) NOT NULL,
  model_version VARCHAR(64) NOT NULL,
  text_hash VARCHAR(64) NOT NULL
);
COMMENT ON TABLE chunk IS '챗봇 검색용 조각 (RAG)';
COMMENT ON COLUMN chunk.item_id IS '어느 공고의 조각';
COMMENT ON COLUMN chunk.field IS '어느 칸의 글인지';
COMMENT ON COLUMN chunk.content IS '조각 글';
COMMENT ON COLUMN chunk.embedding IS '글의 벡터 (pgvector)';
COMMENT ON COLUMN chunk.doc_id IS '문서 번호 (공고 여러 개를 묶은 문서는 같은 번호)';
COMMENT ON COLUMN chunk.model IS '벡터를 만든 모델 이름';
COMMENT ON COLUMN chunk.model_version IS '벡터를 만든 모델 버전';
COMMENT ON COLUMN chunk.text_hash IS '글 지문 (글이 바뀌었는지 비교)';

CREATE TABLE item_doc (
  item_id VARCHAR(80) PRIMARY KEY REFERENCES item(item_id),
  card JSONB NOT NULL,
  checked_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
COMMENT ON TABLE item_doc IS '비서가 찾아 둔 신청 서류 (정책 하나에 한 줄, 모든 사용자가 같이 씀)';
COMMENT ON COLUMN item_doc.item_id IS '어느 정책의 서류';
COMMENT ON COLUMN item_doc.card IS '찾은 결과: 서류 목록·양식 링크·신청 기간과 공고 문장 (app/docs의 인계 카드)';
COMMENT ON COLUMN item_doc.checked_at IS '찾아본 시각. 7일(못 찾은 것은 하루)이 지나면 다시 찾는다';

CREATE TABLE chat_session (
  session_id BIGSERIAL PRIMARY KEY,
  user_id BIGINT REFERENCES users(user_id),
  title VARCHAR(100),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  deleted_at TIMESTAMPTZ
);
COMMENT ON TABLE chat_session IS '챗봇 대화방';
COMMENT ON COLUMN chat_session.user_id IS '회원 (로그인 안 하면 빈 값)';
COMMENT ON COLUMN chat_session.title IS '대화 제목';
COMMENT ON COLUMN chat_session.deleted_at IS '삭제 시각 (보관 기간 지나면 지움)';

CREATE TABLE chat_message (
  message_id BIGSERIAL PRIMARY KEY,
  session_id BIGINT NOT NULL REFERENCES chat_session(session_id),
  role VARCHAR(10) NOT NULL,
  content TEXT NOT NULL,
  model VARCHAR(40),
  input_tokens INT,
  output_tokens INT,
  latency_ms INT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
COMMENT ON TABLE chat_message IS '챗봇 메시지';
COMMENT ON COLUMN chat_message.session_id IS '대화방';
COMMENT ON COLUMN chat_message.role IS 'user / assistant';
COMMENT ON COLUMN chat_message.content IS '내용';
COMMENT ON COLUMN chat_message.model IS '답한 모델';
COMMENT ON COLUMN chat_message.input_tokens IS '입력 토큰 (비용 계산)';
COMMENT ON COLUMN chat_message.output_tokens IS '출력 토큰';
COMMENT ON COLUMN chat_message.latency_ms IS '응답 시간';

CREATE TABLE chat_message_source (
  message_id BIGINT NOT NULL REFERENCES chat_message(message_id),
  item_id VARCHAR(80) NOT NULL REFERENCES item(item_id),
  rank INT
,
  PRIMARY KEY (message_id, item_id)
);
COMMENT ON TABLE chat_message_source IS '답에 쓴 근거 공고';
COMMENT ON COLUMN chat_message_source.message_id IS '메시지';
COMMENT ON COLUMN chat_message_source.item_id IS '근거 공고';
COMMENT ON COLUMN chat_message_source.rank IS '몇 번째 근거';

CREATE TABLE alert_rule (
  rule_id BIGSERIAL PRIMARY KEY,
  user_id BIGINT NOT NULL REFERENCES users(user_id),
  rule_type VARCHAR(20) NOT NULL,
  category VARCHAR(20),
  days_before INT,
  enabled BOOLEAN NOT NULL DEFAULT true,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
COMMENT ON TABLE alert_rule IS '알림 조건';
COMMENT ON COLUMN alert_rule.user_id IS '회원';
COMMENT ON COLUMN alert_rule.rule_type IS 'NEW(새 공고) / DEADLINE(마감 임박) / CASH(지원금만)';
COMMENT ON COLUMN alert_rule.category IS '분야 (빈 값이면 전체)';
COMMENT ON COLUMN alert_rule.days_before IS '마감 며칠 전에 알릴지';

CREATE TABLE alert_log (
  alert_id BIGSERIAL PRIMARY KEY,
  user_id BIGINT NOT NULL REFERENCES users(user_id),
  item_id VARCHAR(80) NOT NULL REFERENCES item(item_id),
  rule_id BIGINT REFERENCES alert_rule(rule_id),
  alert_type VARCHAR(20) NOT NULL,
  status VARCHAR(10) NOT NULL,
  sent_at TIMESTAMPTZ NOT NULL DEFAULT now()
,
  UNIQUE (user_id, item_id, alert_type)
);
COMMENT ON TABLE alert_log IS '보낸 알림 (같은 알림 두 번 안 보내기)';
COMMENT ON COLUMN alert_log.user_id IS '받은 회원';
COMMENT ON COLUMN alert_log.item_id IS '알린 공고';
COMMENT ON COLUMN alert_log.rule_id IS '어떤 조건으로';
COMMENT ON COLUMN alert_log.alert_type IS 'NEW / DEADLINE / LIFE_EVENT';
COMMENT ON COLUMN alert_log.status IS 'SENT / FAILED';

CREATE TABLE life_event (
  event_id BIGSERIAL PRIMARY KEY,
  user_id BIGINT NOT NULL REFERENCES users(user_id),
  event_type VARCHAR(30) NOT NULL,
  event_date DATE NOT NULL,
  memo TEXT,
  notified_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
COMMENT ON TABLE life_event IS '생애 이벤트 (비서가 미리 알릴 일정)';
COMMENT ON COLUMN life_event.user_id IS '회원';
COMMENT ON COLUMN life_event.event_type IS 'AGE(나이 도달) / GRADUATION / JOB_CHANGE / MOVE / MILITARY_ENLIST(입대 예정) / MILITARY_DISCHARGE(전역 예정) 등';
COMMENT ON COLUMN life_event.event_date IS '예정일';
COMMENT ON COLUMN life_event.memo IS '내용';
COMMENT ON COLUMN life_event.notified_at IS '알린 시각';

CREATE TABLE thread (
  thread_id BIGSERIAL PRIMARY KEY,
  user_id BIGINT NOT NULL REFERENCES users(user_id),
  item_id VARCHAR(80) REFERENCES item(item_id),
  thread_type VARCHAR(20) NOT NULL,
  title VARCHAR(100),
  status VARCHAR(20) NOT NULL DEFAULT 'OPEN',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
COMMENT ON TABLE thread IS '문서 쓰레드 (자소서·부동산 서류 준비)';
COMMENT ON COLUMN thread.user_id IS '회원';
COMMENT ON COLUMN thread.item_id IS '관련 공고';
COMMENT ON COLUMN thread.thread_type IS 'COVER_LETTER / HOUSING';
COMMENT ON COLUMN thread.status IS 'OPEN / DONE';

CREATE TABLE thread_doc (
  doc_id BIGSERIAL PRIMARY KEY,
  thread_id BIGINT NOT NULL REFERENCES thread(thread_id),
  version INT NOT NULL,
  doc_type VARCHAR(20),
  content TEXT,
  file_url TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
COMMENT ON TABLE thread_doc IS '쓰레드 문서 (버전별)';
COMMENT ON COLUMN thread_doc.thread_id IS '쓰레드';
COMMENT ON COLUMN thread_doc.version IS '몇 번째 초안';
COMMENT ON COLUMN thread_doc.doc_type IS 'DRAFT / REVIEWED / UPLOAD';
COMMENT ON COLUMN thread_doc.content IS '본문';
COMMENT ON COLUMN thread_doc.file_url IS '첨부 파일 위치 (S3)';

CREATE TABLE ingest_run (
  run_id BIGSERIAL PRIMARY KEY,
  source VARCHAR(30) NOT NULL,
  started_at TIMESTAMPTZ NOT NULL,
  finished_at TIMESTAMPTZ,
  row_count INT,
  status VARCHAR(10) NOT NULL,
  message TEXT
);
COMMENT ON TABLE ingest_run IS '데이터 적재 기록';
COMMENT ON COLUMN ingest_run.source IS '출처';
COMMENT ON COLUMN ingest_run.row_count IS '넣은 행';
COMMENT ON COLUMN ingest_run.status IS 'SUCCESS / FAILED';
COMMENT ON COLUMN ingest_run.message IS '실패 이유';
