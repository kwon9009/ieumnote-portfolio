"""위기 알림 주소 스키마 (P4 4-2): 확인 처리 · 새 알림 폴링 · 알림 한 줄 · 머리말 알림 창(F2)."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class AlertRowOut(BaseModel):
    """알림 한 줄 — 홈 알림 내역(4-1)과 머리말 알림 창(F2)이 같은 줄을 쓴다(services/run_summary.alert_row). 상태(level)는 결과 화면과 같은 계산."""
    id: int
    student_id: int
    display_code: str
    name: str  # 학생 이름 — 줄엔 '강하루 2-1-07'로 (4-9, F25-b)
    case_id: int | None  # 그 학생의 가장 최근 케이스 — 띠의 학생 코드를 누르면 케이스로 (없으면 학생 화면으로) (4-4)
    run_id: int | None
    item_no: int | None
    source: str
    level: Literal["crisis", "check"]
    answer_changed: bool
    detail: str
    created_at: datetime
    acknowledged_by_name: str | None  # 확인한 상담사 이름 (아직이면 비어 있음)
    acknowledged_at: datetime | None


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
    backup_attention: Literal["backup", "db"] | None = None  # 헤더 이름 옆 표시(F5-2b, 결정 46): backup = 백업 확인 필요 · db = 기록 파일(DB) 이상(헤더 한 줄) — 새 요청 없이 이 폴링에 얹는다


class AlertListOut(BaseModel):
    """머리말 알림 창 (F2, 피드백 ① — 많아도 전부 확인): 아직 확인하지 않은 알림은 전부(처음 열 때만), 확인한 알림은 최근 것부터 한 장씩."""
    unacked: list[AlertRowOut]  # 처음 열 때(before 없음)만 — 전부, 최근 것부터. '더 보기'에서는 비어 있다
    acked: list[AlertRowOut]  # 확인한 알림 한 장(20건), 최근 것부터
    more: bool  # 이보다 오래된 확인한 알림이 더 있는가 — '더 보기' 단추
