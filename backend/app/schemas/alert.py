from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class AlertRowOut(BaseModel):
    """알림 한 줄. 홈과 알림 창이 함께 쓴다."""

    id: int
    student_id: int
    display_code: str
    name: str
    case_id: int | None  # 가장 최근 케이스
    run_id: int | None
    item_no: int | None
    source: str
    level: Literal["crisis", "check"]
    answer_changed: bool
    detail: str
    created_at: datetime
    acknowledged_by_name: str | None
    acknowledged_at: datetime | None


class AlertAckOut(BaseModel):
    """확인 처리 결과. 이미 확인한 알림이면 처음 확인한 사람과 시각을 돌려준다."""

    id: int
    acknowledged_by: int
    acknowledged_by_name: str
    acknowledged_at: datetime
    already_acknowledged: bool


class PendingAlertsOut(BaseModel):
    """폴링 응답. 열람 기록을 남기지 않으므로 학생이나 문항은 넣지 않는다."""

    unacked: int
    crisis_unacked: int  # 지금도 위기 상태인 알림의 수
    newest_crisis_id: int | None
    newest_unacked_id: int | None
    backup_attention: Literal["backup", "db"] | None = None  # backup: 백업 확인 필요, db: DB 파일 이상


class AlertListOut(BaseModel):
    """unacked는 처음 조회할 때만 채우고, acked는 20건씩 이어서 조회한다."""

    unacked: list[AlertRowOut]
    acked: list[AlertRowOut]
    more: bool
