"""위기 알림 주소 스키마 (P4 4-2): 확인 처리 · 새 알림 폴링."""
from datetime import datetime

from pydantic import BaseModel


class AlertAckOut(BaseModel):
    """확인 처리 결과. 처음 확인한 사람 · 시각이 기록이다 — 이미 확인된 알림을 다시 눌러도 바뀌지 않는다."""
    id: int
    acknowledged_by: int
    acknowledged_by_name: str
    acknowledged_at: datetime  # 한국 시간
    already_acknowledged: bool  # 이미 확인된 알림이었으면 true (위 사람 · 시각은 처음 것 그대로)


class PendingAlertsOut(BaseModel):
    """아직 확인하지 않은 알림의 수 — 대시보드가 몇 초마다 물어 새 알림을 알아챈다 (폴링).
    내용(학생 · 문항)은 주지 않고 수와 번호만 — 그래서 열람 기록을 남기지 않는다."""
    unacked: int  # 아직 확인하지 않은 알림 전체 (위기 + 확인 권장)
    crisis_unacked: int  # 그중 지금도 '위기' 상태인 것 — 대시보드 띠에 오르는 수
    newest_crisis_id: int | None  # 띠에 오를 가장 최근 알림의 번호 — 바뀌면 화면이 대시보드를 다시 받는다
    newest_unacked_id: int | None  # 수준과 상관없이 가장 최근 미확인 알림의 번호 — '확인 1건 + 새 확인 권장 1건'처럼 수가 그대로인 변화도 잡으려고
