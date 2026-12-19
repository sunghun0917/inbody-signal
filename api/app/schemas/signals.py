from datetime import date, datetime
import re
from typing import Literal

from pydantic import BaseModel, field_validator, model_validator

from app.core.config import KST


Mode = Literal["현재", "재생"]


class Scope(BaseModel):
    mode: Mode
    as_of: date

    @field_validator("as_of", mode="before")
    @classmethod
    def check_date_format(cls, value):
        if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError("날짜를 YYYY-MM-DD 형식으로 입력하세요.")
        return value

    @model_validator(mode="after")
    def check_replay_date(self):
        if self.mode == "재생" and self.as_of > datetime.now(KST).date():
            raise ValueError("재생 기준일은 오늘 이후일 수 없습니다.")
        return self


class RunItem(BaseModel):
    id: int
    source: str
    from_saved: bool
    status: Literal["실행 중", "성공", "실패", "일부 실패"]
    new_count: int
    changed_count: int
    duplicate_count: int
    failed_count: int
    error: str | None
    started_at: datetime
    finished_at: datetime | None


class RunList(BaseModel):
    items: list[RunItem]
