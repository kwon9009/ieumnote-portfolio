"""학교 설정. 학교 공용 설정(school_settings)과 상담사마다의 나이스 입력값.

상담분류와 Wee 설치 구분, 상담사 소속의 보기는 「2025 위(Wee) 클래스 및 센터 운영 가이드」 129쪽 서식 3을 따른다.
1학기는 3월 1일에 시작하고, 2학기 시작일은 학교장이 정한다(초·중등교육법 시행령 제44조).
"""

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.clock import now_kst
from ..models import Counselor, SchoolSeal, SchoolSetting

CATEGORIES = ("전문상담", "순회상담")
WEE = ("Wee클래스", "Wee센터")
AFFILIATIONS = ("전문상담교사", "전문상담사", "임상심리사")  # 이 밖의 소속은 직접 적는다
DEFAULT_CATEGORY, DEFAULT_WEE, DEFAULT_AFFILIATION = "전문상담", "Wee클래스", "전문상담교사"
DEFAULT_TERM = "09-01"  # 'MM-DD'
DEFAULT_PERIODS = ["09:00", "09:55", "10:50", "11:45", "13:30", "14:25", "15:20"]
MAX_SEAL_KB = 1024
MAX_SEAL_BYTES = MAX_SEAL_KB * 1024
DAYS_IN_MONTH = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def load_school(db: Session) -> SchoolSetting | None:
    return db.get(SchoolSetting, 1)


def school_values(db: Session) -> dict:
    """학교 공용 설정. 저장한 적이 없으면 기본값."""
    row = load_school(db)
    if row is None:
        return {
            "name": "",
            "wee": DEFAULT_WEE,
            "second_term_from": DEFAULT_TERM,
            "periods": list(DEFAULT_PERIODS),
            "updated_at": None,
            "updated_by": None,
        }
    return {
        "name": row.name,
        "wee": row.wee,
        "second_term_from": row.second_term_from,
        "periods": json.loads(row.periods),
        "updated_at": row.updated_at,
        "updated_by": row.editor.name if row.editor is not None else None,
    }


def check_school(values: dict) -> dict:
    """스키마에서 걸러지지 않는 값을 확인한다(없는 날짜, 교시 순서 등). 틀리면 ValueError."""
    term = values["second_term_from"]
    month, day = int(term[:2]), int(term[3:])
    if not (1 <= month <= 12 and 1 <= day <= DAYS_IN_MONTH[month - 1]):
        raise ValueError("2학기 시작일이 달력에 없는 날입니다.")
    if (month, day) <= (3, 1):
        raise ValueError("2학기 시작일은 3월 2일부터 12월 31일 사이여야 합니다.")
    minutes = []
    for clock in values["periods"]:
        hour, minute = int(clock[:2]), int(clock[3:])
        if hour > 23 or minute > 59:
            raise ValueError("교시 시각이 올바르지 않습니다.")
        minutes.append(hour * 60 + minute)
    if any(later <= earlier for earlier, later in zip(minutes, minutes[1:])):
        raise ValueError("교시 시각은 앞 교시보다 늦어야 합니다.")
    return {
        "name": values["name"].strip(),
        "wee": values["wee"],
        "second_term_from": term,
        "periods": list(values["periods"]),
    }


def save_school(db: Session, values: dict, counselor: Counselor) -> None:
    """학교 공용 설정을 저장한다."""
    row = load_school(db)
    if row is None:
        row = SchoolSetting(id=1)
        db.add(row)
    row.name = values["name"]
    row.wee = values["wee"]
    row.second_term_from = values["second_term_from"]
    row.periods = json.dumps(values["periods"])
    row.updated_by = counselor.id
    row.updated_at = now_kst()


def my_values(counselor: Counselor) -> dict:
    """나이스 파일에 넣을 내 값. 비어 있으면 기본값."""
    return {
        "neis_category": counselor.neis_category or DEFAULT_CATEGORY,
        "neis_affiliation": counselor.neis_affiliation or DEFAULT_AFFILIATION,
    }


def seal_values(db: Session) -> dict | None:
    """직인 그림의 정보(형식, 크기, 올린 시각과 사람)."""
    row = db.execute(
        select(SchoolSeal.content_type, SchoolSeal.size, SchoolSeal.uploaded_at, Counselor.name)
        .outerjoin(Counselor, Counselor.id == SchoolSeal.uploaded_by)
        .where(SchoolSeal.id == 1)
    ).one_or_none()
    if row is None:
        return None
    return {"content_type": row.content_type, "size": row.size, "uploaded_at": row.uploaded_at, "uploaded_by": row.name}


def save_seal(db: Session, data: bytes, content_type: str, counselor: Counselor) -> None:
    """직인 그림을 저장한다."""
    row = db.get(SchoolSeal, 1)
    if row is None:
        row = SchoolSeal(id=1)
        db.add(row)
    row.content_type = content_type
    row.size = len(data)
    row.data = data
    row.uploaded_by = counselor.id
    row.uploaded_at = now_kst()


def delete_seal(db: Session) -> bool:
    """직인 그림을 지운다."""
    row = db.get(SchoolSeal, 1)
    if row is None:
        return False
    db.delete(row)
    return True


def settings_out(db: Session, counselor: Counselor) -> dict:
    return {
        "school": {**school_values(db), "seal": seal_values(db)},
        "me": my_values(counselor),
        "options": {"category": list(CATEGORIES), "wee": list(WEE), "affiliation": list(AFFILIATIONS)},
    }
