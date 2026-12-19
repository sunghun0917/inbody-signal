CREATE TYPE collection_source AS ENUM ('나라장터', '지방정부 공공문서', '지방의회 회의록', '정책브리핑', '복지부 RSS', 'Perplexity 검색', '인바디 홈페이지', '기존 자료');
CREATE TYPE run_status AS ENUM ('실행 중', '성공', '일부 실패', '실패');
CREATE TYPE document_type AS ENUM ('조달 자료', '의회 회의록', '지자체·공공기관', '정책 자료', '언론', '인바디 홈페이지', '그 밖');
CREATE TYPE document_status AS ENUM ('원문 확인', '원문 확인 대기', '수집 금지', '읽기 실패');
CREATE TYPE ai_task AS ENUM ('내용 추출', '사례 비교');
CREATE TYPE ai_status AS ENUM ('성공', '실패');
CREATE TYPE event_kind AS ENUM ('구매', '사업', '정책', '협약', '활용');
CREATE TYPE event_scope AS ENUM ('직접', '참고');
CREATE TYPE stage_kind AS ENUM ('소식', '협약', '예산', '발주계획', '사전규격', '입찰공고', '낙찰', '계약', '설치');
CREATE TYPE link_status AS ENUM ('확정', '후보');
CREATE TYPE judgment_mode AS ENUM ('현재', '재생');
CREATE TYPE judgment_category AS ENUM ('구매 진행', '구매 이력', '수요 가능성', '진행 확인 안 됨', '걸러냄');
CREATE TYPE judgment_result AS ENUM ('우선 대응', '추가 확인', '참고');
CREATE TYPE demand_direction AS ENUM ('증가', '감소', '모름');

CREATE TABLE collection_run (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  source collection_source NOT NULL,
  from_saved boolean NOT NULL DEFAULT false,
  query jsonb,
  status run_status NOT NULL,
  new_count int NOT NULL DEFAULT 0,
  changed_count int NOT NULL DEFAULT 0,
  duplicate_count int NOT NULL DEFAULT 0,
  failed_count int NOT NULL DEFAULT 0,
  error text,
  started_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz
);

CREATE TABLE document (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  run_id bigint NOT NULL REFERENCES collection_run(id),
  source_type document_type NOT NULL,
  key text NOT NULL,
  content_hash text NOT NULL,
  title text,
  url text,
  status document_status NOT NULL,
  body text,
  attachments jsonb,
  raw jsonb,
  published_at timestamptz,
  time_known boolean NOT NULL DEFAULT false,
  visible_at timestamptz,
  collected_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (key, content_hash)
);

CREATE TABLE event (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  kind event_kind NOT NULL,
  scope event_scope,
  title text NOT NULL,
  org_name text,
  org_type text,
  org_code text,
  region text,
  buyer_org_name text,
  facility text,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE ai_result (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  task ai_task NOT NULL,
  document_id bigint REFERENCES document(id),
  event_id bigint REFERENCES event(id),
  input_hash text NOT NULL,
  model text NOT NULL,
  prompt_version text NOT NULL,
  request jsonb NOT NULL,
  result jsonb,
  status ai_status NOT NULL,
  error text,
  input_tokens int,
  output_tokens int,
  cost_usd numeric(12,6),
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (status <> '성공' OR result IS NOT NULL),
  CHECK (CASE task WHEN '내용 추출' THEN document_id IS NOT NULL AND event_id IS NULL ELSE event_id IS NOT NULL AND document_id IS NULL END)
);

CREATE UNIQUE INDEX ai_result_reuse ON ai_result (task, input_hash, model, prompt_version) WHERE status = '성공';

CREATE TABLE stage (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  event_id bigint NOT NULL REFERENCES event(id),
  document_id bigint NOT NULL REFERENCES document(id),
  kind stage_kind NOT NULL,
  occurred_at timestamptz,
  time_known boolean NOT NULL DEFAULT false,
  link_status link_status NOT NULL,
  link_basis text NOT NULL,
  UNIQUE (event_id, document_id, kind)
);

CREATE TABLE judgment (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  event_id bigint NOT NULL REFERENCES event(id),
  mode judgment_mode NOT NULL,
  as_of timestamptz NOT NULL,
  rule_version text NOT NULL,
  category judgment_category NOT NULL,
  result judgment_result,
  direction demand_direction NOT NULL,
  summary text NOT NULL,
  reason text NOT NULL,
  evidence jsonb NOT NULL DEFAULT '[]',
  products jsonb NOT NULL DEFAULT '[]',
  similar_cases jsonb NOT NULL DEFAULT '[]',
  next_actions jsonb NOT NULL DEFAULT '[]',
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (event_id, mode, as_of, rule_version),
  CHECK ((result IS NOT NULL) = (category IN ('구매 진행', '수요 가능성')))
);

CREATE TABLE product (
  id int PRIMARY KEY,
  name text NOT NULL,
  category text NOT NULL,
  summary text,
  spec jsonb,
  url text,
  image_url text
);
