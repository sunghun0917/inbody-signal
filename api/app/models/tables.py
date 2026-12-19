from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Identity,
    Index, Integer, Numeric, Text, UniqueConstraint, text,
)
from sqlalchemy.dialects.postgresql import ENUM, JSONB
from sqlalchemy.orm import DeclarativeBase, mapped_column


class Base(DeclarativeBase):
    pass


collection_source = ENUM(
    '나라장터', '지방정부 공공문서', '지방의회 회의록', '정책브리핑', '복지부 RSS', 'Perplexity 검색', '인바디 홈페이지', '기존 자료',
    name="collection_source", create_type=False,
)
run_status = ENUM('실행 중', '성공', '일부 실패', '실패', name="run_status", create_type=False)
document_type = ENUM(
    '조달 자료', '의회 회의록', '지자체·공공기관', '정책 자료', '언론', '인바디 홈페이지', '그 밖',
    name="document_type", create_type=False,
)
document_status = ENUM(
    '원문 확인', '원문 확인 대기', '수집 금지', '읽기 실패',
    name="document_status", create_type=False,
)
ai_task = ENUM('내용 추출', '사례 비교', name="ai_task", create_type=False)
ai_status = ENUM('성공', '실패', name="ai_status", create_type=False)
event_kind = ENUM('구매', '사업', '정책', '협약', '활용', name="event_kind", create_type=False)
event_scope = ENUM('직접', '참고', name="event_scope", create_type=False)
stage_kind = ENUM(
    '소식', '협약', '예산', '발주계획', '사전규격', '입찰공고', '낙찰', '계약', '설치',
    name="stage_kind", create_type=False,
)
link_status = ENUM('확정', '후보', name="link_status", create_type=False)
judgment_mode = ENUM('현재', '재생', name="judgment_mode", create_type=False)
judgment_category = ENUM(
    '구매 진행', '구매 이력', '수요 가능성', '진행 확인 안 됨', '걸러냄',
    name="judgment_category", create_type=False,
)
judgment_result = ENUM('우선 대응', '추가 확인', '참고', name="judgment_result", create_type=False)
demand_direction = ENUM('증가', '감소', '모름', name="demand_direction", create_type=False)


class CollectionRun(Base):
    __tablename__ = "collection_run"

    id = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    source = mapped_column(collection_source, nullable=False)
    from_saved = mapped_column(Boolean, nullable=False, server_default=text("false"))
    query = mapped_column(JSONB(none_as_null=True))
    status = mapped_column(run_status, nullable=False)
    new_count = mapped_column(Integer, nullable=False, server_default=text("0"))
    changed_count = mapped_column(Integer, nullable=False, server_default=text("0"))
    duplicate_count = mapped_column(Integer, nullable=False, server_default=text("0"))
    failed_count = mapped_column(Integer, nullable=False, server_default=text("0"))
    error = mapped_column(Text)
    started_at = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()"),
    )
    finished_at = mapped_column(DateTime(timezone=True))


class Document(Base):
    __tablename__ = "document"
    __table_args__ = (
        UniqueConstraint("key", "content_hash"),
    )

    id = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    run_id = mapped_column(BigInteger, ForeignKey("collection_run.id"), nullable=False)
    source_type = mapped_column(document_type, nullable=False)
    key = mapped_column(Text, nullable=False)
    content_hash = mapped_column(Text, nullable=False)
    title = mapped_column(Text)
    url = mapped_column(Text)
    status = mapped_column(document_status, nullable=False)
    body = mapped_column(Text)
    attachments = mapped_column(JSONB(none_as_null=True))
    raw = mapped_column(JSONB(none_as_null=True))
    published_at = mapped_column(DateTime(timezone=True))
    time_known = mapped_column(Boolean, nullable=False, server_default=text("false"))
    visible_at = mapped_column(DateTime(timezone=True))
    collected_at = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()"),
    )


class Event(Base):
    __tablename__ = "event"

    id = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    kind = mapped_column(event_kind, nullable=False)
    scope = mapped_column(event_scope)
    title = mapped_column(Text, nullable=False)
    org_name = mapped_column(Text)
    org_type = mapped_column(Text)
    org_code = mapped_column(Text)
    region = mapped_column(Text)
    buyer_org_name = mapped_column(Text)
    facility = mapped_column(Text)
    created_at = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()"),
    )


class AiResult(Base):
    __tablename__ = "ai_result"
    __table_args__ = (
        CheckConstraint("status <> '성공' OR result IS NOT NULL"),
        CheckConstraint(
            "CASE task WHEN '내용 추출' THEN document_id IS NOT NULL"
            " AND event_id IS NULL ELSE event_id IS NOT NULL AND document_id IS NULL END",
        ),
        Index(
            "ai_result_reuse", "task", "input_hash", "model", "prompt_version",
            unique=True, postgresql_where=text("status = '성공'"),
        ),
    )

    id = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    task = mapped_column(ai_task, nullable=False)
    document_id = mapped_column(BigInteger, ForeignKey("document.id"))
    event_id = mapped_column(BigInteger, ForeignKey("event.id"))
    input_hash = mapped_column(Text, nullable=False)
    model = mapped_column(Text, nullable=False)
    prompt_version = mapped_column(Text, nullable=False)
    request = mapped_column(JSONB(none_as_null=True), nullable=False)
    result = mapped_column(JSONB(none_as_null=True))
    status = mapped_column(ai_status, nullable=False)
    error = mapped_column(Text)
    input_tokens = mapped_column(Integer)
    output_tokens = mapped_column(Integer)
    cost_usd = mapped_column(Numeric(12, 6))
    created_at = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()"),
    )


class Stage(Base):
    __tablename__ = "stage"
    __table_args__ = (
        UniqueConstraint("event_id", "document_id", "kind"),
    )

    id = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    event_id = mapped_column(BigInteger, ForeignKey("event.id"), nullable=False)
    document_id = mapped_column(BigInteger, ForeignKey("document.id"), nullable=False)
    kind = mapped_column(stage_kind, nullable=False)
    occurred_at = mapped_column(DateTime(timezone=True))
    time_known = mapped_column(Boolean, nullable=False, server_default=text("false"))
    link_status = mapped_column(link_status, nullable=False)
    link_basis = mapped_column(Text, nullable=False)


class Judgment(Base):
    __tablename__ = "judgment"
    __table_args__ = (
        UniqueConstraint("event_id", "mode", "as_of", "rule_version"),
        CheckConstraint("(result IS NOT NULL) = (category IN ('구매 진행', '수요 가능성'))"),
    )

    id = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    event_id = mapped_column(BigInteger, ForeignKey("event.id"), nullable=False)
    mode = mapped_column(judgment_mode, nullable=False)
    as_of = mapped_column(DateTime(timezone=True), nullable=False)
    rule_version = mapped_column(Text, nullable=False)
    category = mapped_column(judgment_category, nullable=False)
    result = mapped_column(judgment_result)
    direction = mapped_column(demand_direction, nullable=False)
    summary = mapped_column(Text, nullable=False)
    reason = mapped_column(Text, nullable=False)
    evidence = mapped_column(JSONB(none_as_null=True), nullable=False, server_default=text("'[]'"))
    products = mapped_column(JSONB(none_as_null=True), nullable=False, server_default=text("'[]'"))
    similar_cases = mapped_column(
        JSONB(none_as_null=True), nullable=False, server_default=text("'[]'"),
    )
    next_actions = mapped_column(
        JSONB(none_as_null=True), nullable=False, server_default=text("'[]'"),
    )
    created_at = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()"),
    )


class Product(Base):
    __tablename__ = "product"

    id = mapped_column(Integer, primary_key=True, autoincrement=False)
    name = mapped_column(Text, nullable=False)
    category = mapped_column(Text, nullable=False)
    summary = mapped_column(Text)
    spec = mapped_column(JSONB(none_as_null=True))
    url = mapped_column(Text)
    image_url = mapped_column(Text)
