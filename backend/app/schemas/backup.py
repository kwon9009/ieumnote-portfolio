"""백업 상태 (F5-2a) — '관리' 창의 한 줄. 경로 · 파일 이름 · 키는 싣지 않는다(경로엔 개인 이름이 들 수 있다)."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class BackupStatusOut(BaseModel):
    last_at: datetime | None       # 마지막으로 만든 백업 시각(한국 시각) — 없으면 아직 백업이 없거나, 지금 백업 폴더를 볼 수 없다(그때는 failure에 까닭)
    running: bool                  # 백업 중(서버가 막 켜져 첫 시도가 끝나기 전도)
    failed_at: datetime | None     # 마지막 백업 뒤에 실패했으면 그 시각(USB 같은 폴더 문제는 지금 다시 본 시각)
    failure: str | None            # 그 까닭과 할 일 한 줄(상담사용)
    attention: Literal["backup", "db"] | None   # 이름 옆 표시(F5-2b): backup = 백업 확인 필요 · db = 기록 파일(DB) 이상
