from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class BackupStatusOut(BaseModel):
    last_at: datetime | None  # 마지막으로 만든 백업의 시각(한국 시간)
    running: bool
    failed_at: datetime | None
    failure: str | None
    attention: Literal["backup", "db"] | None  # backup: 백업 확인 필요, db: DB 파일 이상
