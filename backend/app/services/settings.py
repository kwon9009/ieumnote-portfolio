"""학교 설정 (F14-a, 결정 78): 학교 공용 한 줄과 상담사마다의 나이스 값.

학교 공용(school_settings, id = 1): 학교 이름 · Wee 설치 구분 · 2학기 시작일 · 교시 시각. 줄이 없으면 기본값 — 처음 저장할 때 만든다.
상담사마다(counselors.neis_category · neis_affiliation): 나이스 업로드 파일의 상담분류 · 상담사소속 — 같은 학교라도 전문상담교사와 전문상담사가 다르다.
지금까지 브라우저가 기억하던 값(나이스 값 셋 · 확인서의 학교 이름)을 서버로 옮겼다 — PC를 바꿔도, 다른 상담사가 열어도 같다.

근거(결정 75): 상담분류 · Wee설치여부 · 상담사소속의 보기와 기본값은 「2025 위(Wee) 클래스 및 센터 운영 가이드」 p.129 [서식 3]의 값.
학기는 초·중등교육법 시행령 제44조(1학기는 3월 1일부터 학교장이 정하는 날까지, 2학기는 그 다음 날부터 다음 해 2월 말일까지) — 2학기 시작일만 학교가 정한다.
교시 시각은 법령 · 가이드에 없고 학교마다 달라 설정으로 둔다(기본값은 지금까지 화면에 박혀 있던 7교시 시각).
"""
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.clock import now_kst
from ..models import Counselor, SchoolSeal, SchoolSetting

CATEGORIES = ("전문상담", "순회상담")
WEE = ("Wee클래스", "Wee센터")
AFFILIATIONS = ("전문상담교사", "전문상담사", "임상심리사")   # 가이드 예시 셋 — 그 밖은 직접 적는다
DEFAULT_CATEGORY, DEFAULT_WEE, DEFAULT_AFFILIATION = "전문상담", "Wee클래스", "전문상담교사"
DEFAULT_TERM = "09-01"                                        # 2학기 시작일 'MM-DD'
DEFAULT_PERIODS = ["09:00", "09:55", "10:50", "11:45", "13:30", "14:25", "15:20"]
MAX_PERIODS = 10
MAX_SEAL_KB = 1024                                            # 직인 그림 한 장의 크기 한도. 화면이 긴 변 600px PNG로 줄여 올리므로 보통 수십 KB다
MAX_SEAL_BYTES = MAX_SEAL_KB * 1024
DAYS_IN_MONTH = (31, 29, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def load_school(db: Session) -> SchoolSetting | None:
    return db.get(SchoolSetting, 1)


def school_values(db: Session) -> dict:
    """학교 공용 설정 — 줄이 없으면 기본값(누가 언제는 비어 있다)"""
    row = load_school(db)
    if row is None:
        return {"name": "", "wee": DEFAULT_WEE, "second_term_from": DEFAULT_TERM, "periods": list(DEFAULT_PERIODS), "updated_at": None, "updated_by": None}
    return {"name": row.name, "wee": row.wee, "second_term_from": row.second_term_from, "periods": json.loads(row.periods),
            "updated_at": row.updated_at, "updated_by": row.editor.name if row.editor is not None else None}


def check_school(values: dict) -> dict:
    """모양(글자 수 · 'MM-DD' · 'HH:MM' · 개수)은 스키마가 봤다. 여기선 뜻 — 달력에 있는 날인지, 2학기가 1학기 뒤인지, 교시가 차례대로인지. 틀리면 ValueError(화면에 그대로)"""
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
    return {"name": values["name"].strip(), "wee": values["wee"], "second_term_from": term, "periods": list(values["periods"])}


def save_school(db: Session, values: dict, counselor: Counselor) -> None:
    """학교 공용 한 줄을 만들거나 고친다(누가 언제). commit은 부르는 쪽"""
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
    """나이스 파일의 내 값 — 비어 있으면 가이드 예시의 기본값"""
    return {"neis_category": counselor.neis_category or DEFAULT_CATEGORY, "neis_affiliation": counselor.neis_affiliation or DEFAULT_AFFILIATION}


def seal_values(db: Session) -> dict | None:
    """직인 그림의 사실(종류, 크기, 올린 때와 사람). 그림 바이트는 읽지 않는다. 올린 그림이 없으면 None (F25-q, 결정 157)"""
    row = db.execute(select(SchoolSeal.content_type, SchoolSeal.size, SchoolSeal.uploaded_at, Counselor.name)
                     .outerjoin(Counselor, Counselor.id == SchoolSeal.uploaded_by).where(SchoolSeal.id == 1)).one_or_none()
    if row is None:
        return None
    return {"content_type": row.content_type, "size": row.size, "uploaded_at": row.uploaded_at, "uploaded_by": row.name}


def save_seal(db: Session, data: bytes, content_type: str, counselor: Counselor) -> None:
    """직인 그림을 넣거나 바꾼다. 학교에 한 장뿐이라 늘 같은 줄(id = 1)이다. commit은 부르는 쪽"""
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
    """직인 그림을 지운다. 지울 것이 없었으면 False. commit은 부르는 쪽"""
    row = db.get(SchoolSeal, 1)
    if row is None:
        return False
    db.delete(row)
    return True


def settings_out(db: Session, counselor: Counselor) -> dict:
    return {"school": {**school_values(db), "seal": seal_values(db)}, "me": my_values(counselor),
            "options": {"category": list(CATEGORIES), "wee": list(WEE), "affiliation": list(AFFILIATIONS)}}
