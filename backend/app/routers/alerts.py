"""위기 알림 주소 (P4 4-2) — 확인 처리와 '새 알림이 있나' 폴링, 그리고 머리말 알림 창의 목록(F2). 자기 학생의 알림만 다룬다."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session, selectinload

from ..core import backups
from ..core.clock import now_kst
from ..database import get_db
from ..deps import get_current_counselor, get_my_alert  # get_my_alert: 주소의 alert_id가 '내 학생의 알림'일 때만 (아니면 404)
from ..models import AssessmentRun, AuditLog, Counselor, RiskAlert, Student
from ..schemas.alert import AlertAckOut, AlertListOut, PendingAlertsOut
from ..services.run_summary import acknowledger_names, alert_row, level_of
from ..services.student_rows import latest_case_of

router = APIRouter()

ALERTS_PAGE = 20  # 머리말 알림 창: 확인한 알림은 20건씩 — '더 보기'로 이어서 (F2)


@router.post("/alerts/{alert_id}/ack", response_model=AlertAckOut)
def acknowledge_alert(
    alert: Annotated[RiskAlert, Depends(get_my_alert)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """확인 처리: 누가 · 언제 확인했는지 남긴다 (설계 원칙 '사람의 확인 행위를 데이터로').
    이미 확인된 알림은 그대로 둔다 — 처음 본 사람과 시각이 기록이다. 알림은 지우지 않는다 (2-4 ②).
    """
    already = alert.acknowledged_at is not None
    if not already:
        alert.acknowledged_by = counselor.id
        alert.acknowledged_at = now_kst()  # 한국 시간 — 알림 생성 시각과 같은 기준
        db.commit()
    who = counselor if alert.acknowledged_by == counselor.id else db.get(Counselor, alert.acknowledged_by)
    return {
        "id": alert.id,
        "acknowledged_by": alert.acknowledged_by,
        "acknowledged_by_name": who.name if who else "상담사",
        "acknowledged_at": alert.acknowledged_at,
        "already_acknowledged": already,
    }


@router.get("/alerts/pending", response_model=PendingAlertsOut)
def pending_alerts(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """아직 확인하지 않은 내 학생의 알림 수. 대시보드가 몇 초마다 부른다 — 수와 번호만 주고 열람 기록은 남기지 않는다
    (내용은 대시보드를 다시 받을 때 본다, 그때 열람 기록이 남는다). '위기' 상태는 결과 화면과 같은 계산(level_of)."""
    unacked = (
        db.query(RiskAlert)
        .join(RiskAlert.student)
        .filter(Student.counselor_id == counselor.id, RiskAlert.acknowledged_at.is_(None))  # 권한 필터는 DB에서
        .options(selectinload(RiskAlert.run).selectinload(AssessmentRun.assessment))  # 상태 계산에 정의가 필요하다
        .order_by(RiskAlert.created_at.desc(), RiskAlert.id.desc())
        .all()
    )
    crisis = [alert for alert in unacked if level_of(alert) == "crisis"]
    return {
        "unacked": len(unacked),
        "crisis_unacked": len(crisis),
        "newest_crisis_id": crisis[0].id if crisis else None,
        "newest_unacked_id": unacked[0].id if unacked else None,
        "backup_attention": backups.attention(backups.database_file(db.connection())),  # 헤더 이름 옆 표시(F5-2b) — 열람 기록 없음
    }


@router.get("/alerts", response_model=AlertListOut)
def list_alerts(
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
    before: Annotated[int | None, Query(ge=1)] = None,
):
    """머리말 알림 창 (F2, 피드백 ① — '많아도 전부 확인'). 처음 열면(before 없음) 아직 확인하지 않은 알림 전부 + 확인한 알림 최근 20건,
    '더 보기'(before = 앞에서 받은 마지막 알림 번호)는 그보다 오래된 확인한 알림 20건. 순서는 홈 알림 내역과 같이 만든 시각이 늦은 것부터
    (같은 시각이면 번호가 큰 것) — 그래서 이어 받기도 (만든 시각, 번호)로 자른다. 줄 모양 · 상태는 홈 내역과 같은 계산(alert_row).
    부를 때마다 열람 기록 한 줄(view_alerts) — 학생 이름과 위기 내용이 나오므로(대시보드와 같은 원칙, 1-6). 폴링(/alerts/pending)은 기록하지 않는다."""
    mine = (
        db.query(RiskAlert)
        .join(RiskAlert.student)
        .filter(Student.counselor_id == counselor.id)  # 권한 필터는 DB에서
        .options(
            selectinload(RiskAlert.student).selectinload(Student.cases),  # 줄의 학생 코드 · 이름, 학생 코드가 갈 가장 최근 케이스
            selectinload(RiskAlert.run).selectinload(AssessmentRun.assessment),  # 지금 상태 계산에 그 실시의 답과 검사 정의가 필요하다
        )
    )
    newest = (RiskAlert.created_at.desc(), RiskAlert.id.desc())
    unacked = [] if before is not None else mine.filter(RiskAlert.acknowledged_at.is_(None)).order_by(*newest).all()

    acked = mine.filter(RiskAlert.acknowledged_at.is_not(None))
    if before is not None:
        cursor = db.get(RiskAlert, before)
        if cursor is None or cursor.student.counselor_id != counselor.id:  # 남의 알림이든 없는 번호든 같은 404 (확인 처리와 같은 문구)
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="알림을 찾을 수 없습니다.")
        acked = acked.filter(or_(RiskAlert.created_at < cursor.created_at,
                                 and_(RiskAlert.created_at == cursor.created_at, RiskAlert.id < cursor.id)))
    page = acked.order_by(*newest).limit(ALERTS_PAGE + 1).all()  # 한 건 더 받아 '더 보기'가 있는지 안다
    more = len(page) > ALERTS_PAGE
    page = page[:ALERTS_PAGE]

    names = acknowledger_names(db, unacked + page)  # 확인한 상담사 이름
    def row(alert: RiskAlert) -> dict:
        case = latest_case_of(alert.student)
        return alert_row(alert, alert.student, case.id if case else None, alert.run, names.get(alert.acknowledged_by))

    out = {"unacked": [row(alert) for alert in unacked], "acked": [row(alert) for alert in page], "more": more}  # 줄은 커밋 전에 — 커밋하면 알림 · 학생 · 실시가 만료돼 줄마다 다시 읽는다 (F4-1, 홈과 같은 까닭)
    db.add(AuditLog(counselor_id=counselor.id, action="view_alerts", target_type="counselor", target_id=counselor.id))  # 열람 기록
    db.commit()
    return out
