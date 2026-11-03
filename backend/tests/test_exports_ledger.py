"""실적 내보내기 ② (F9-b-②): 상담관리대장(줄 · 일시 글자 · 제목 · 엑셀 · 이름 가리기 · 결재 올림)과 위기 학생 명단(누가 드나 · 순서 · 연락처 · 엑셀 · 접속기록)."""
from datetime import date, datetime
from io import BytesIO

from openpyxl import load_workbook

from app.models import AuditLog, Student
from app.services.exports import CRISIS_COLUMNS, LEDGER_COLUMNS, period_label, when_text

FULL = {"kind": "student", "content": "회기", "method": "in_person", "minutes": 45, "neis_type": "학업"}


def case_of(client, headers, code):
    return next(row for row in client.get("/api/students", headers=headers).json() if row["display_code"] == code)


def note(client, headers, case_id, held_at, **body):
    response = client.post(f"/api/cases/{case_id}/notes", json={**FULL, "held_at": held_at, **body}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def ledger(client, headers, start, end):
    response = client.get("/api/exports/ledger", params={"start": start, "end": end}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def sheet_rows(content: bytes) -> list[list]:
    return [[cell.value for cell in row] for row in load_workbook(BytesIO(content)).active.iter_rows()]


# ── 상담관리대장 ──────────────────────────────────────────
def test_ledger_rows_are_my_client_notes_in_order_with_seat_topic_opinion_plan(client, login_as):
    """기간의 내 상담일지(학생 · 보호자 · 교사, 접수 전 기록 포함)가 일시순 연번으로. 내담자 자리 · 고유번호 · 상담주제 · 상담의견(한 줄 또는 자동) · 조치계획(다음 계획). '기타' · 지운 일지 · 남의 일지는 없다"""
    me = login_as("test@school.kr")
    a07 = case_of(client, me, "2-1-07")
    first = note(client, me, a07["latest_case"]["id"], "2026-09-01T14:00:00", next_plan="수면 기록 확인")
    guardian = note(client, me, a07["latest_case"]["id"], "2026-09-03T16:00:00", kind="guardian", method="phone", minutes=20, neis_type="학생관련상담", neis_line="보호자와 통화, 수면 패턴 공유")
    other_kind = note(client, me, a07["latest_case"]["id"], "2026-09-02T14:00:00", kind="other", neis_type=None)
    gone = note(client, me, a07["latest_case"]["id"], "2026-09-04T14:00:00")
    assert client.delete(f"/api/notes/{gone['id']}", headers=me).status_code == 204
    c11 = case_of(client, me, "2-3-11")
    quick = client.post(f"/api/students/{c11['id']}/notes", json={"held_at": "2026-09-05T10:00:00", "kind": "teacher", "content": "담임 상의", "minutes": 10, "neis_type": "정서발달"}, headers=me).json()

    body = ledger(client, me, "2026-09-01", "2026-09-30")

    assert body["title"] == "2026년 9월 상담관리대장" and body["ledger_until"] is None
    rows = body["rows"]
    assert [(row["no"], row["held_at"][:10]) for row in rows] == [(1, "2026-09-01"), (2, "2026-09-03"), (3, "2026-09-05")]
    one, two, three = rows
    assert (one["student_code"], one["student_name"], one["who"], one["group"], one["neis_type"], one["opinion"], one["plan"], one["title"]) == ("2-1-07", "강하루", "학생 본인", "개인상담", "학업", "학업 관련 개인상담", "수면 기록 확인", None)
    assert one["case_id"] == a07["latest_case"]["id"] and one["student_id"] == a07["id"]
    assert (two["who"], two["group"], two["opinion"], two["minutes"]) == ("보호자", "학부모상담", "보호자와 통화, 수면 패턴 공유", 20)
    assert (three["student_code"], three["student_name"], three["who"], three["group"], three["case_id"], three["case_no"]) == ("2-3-11", "정우주", "교사", "교원 자문", None, None)
    assert len(rows) == 3 and first["id"] != guardian["id"] != quick["id"] != other_kind["id"]   # 기타 · 지운 일지는 세 줄에 없다
    assert ledger(client, login_as("other@school.kr"), "2026-09-01", "2026-09-30")["rows"] == []


def test_when_text_and_period_label():
    assert when_text(datetime(2026, 10, 29, 14, 0), 45) == "2026.10.29.(목) 14:00~14:45"
    assert when_text(datetime(2026, 3, 10, 9, 0), None) == "2026.03.10.(화) 09:00"
    assert period_label(date(2026, 10, 1), date(2026, 10, 31)) == "2026년 10월 상담관리대장"
    assert period_label(date(2026, 12, 1), date(2026, 12, 31)) == "2026년 12월 상담관리대장"
    assert period_label(date(2026, 9, 1), date(2027, 2, 28)) == "2026.09.01~2027.02.28 상담관리대장"


def test_ledger_file_has_title_header_and_hidden_names(client, login_as, db):
    """엑셀: 1줄 제목 · 3줄 열 이름 · 4줄부터 줄. 이름 가리기면 내담자 칸에 자리만. 나이스 파일을 만들면 NEIS 상담제목이 채워진다. 접속기록 view_ledger · export_ledger"""
    me = login_as("test@school.kr")
    case_id = case_of(client, me, "2-1-07")["latest_case"]["id"]
    note(client, me, case_id, "2026-09-01T14:00:00", next_plan="다음 주 확인")
    ledger(client, me, "2026-09-01", "2026-09-30")

    response = client.post("/api/exports/ledger/file", json={"start": "2026-09-01", "end": "2026-09-30"}, headers=me)

    assert response.status_code == 200 and 'filename="ledger_2026-09-01_2026-09-30.xlsx"' in response.headers["content-disposition"]
    lines = sheet_rows(response.content)
    assert lines[0][0] == "2026년 9월 상담관리대장" and lines[2] == LEDGER_COLUMNS
    assert lines[3] == [1, "2026.09.01.(화) 14:00~14:45", None, "2-1-07 강하루", "개인상담 › 학업", "학업 관련 개인상담", "다음 주 확인"]
    assert client.post("/api/exports/neis/file", json={"start": "2026-09-01", "end": "2026-09-30"}, headers=me).status_code == 200   # 나이스 파일 → 제목이 생긴다
    hidden = sheet_rows(client.post("/api/exports/ledger/file", json={"start": "2026-09-01", "end": "2026-09-30", "hide_names": True}, headers=me).content)
    assert hidden[3][2] == "20260901_1" and hidden[3][3] == "2-1-07"
    empty = sheet_rows(client.post("/api/exports/ledger/file", json={"start": "2030-01-01", "end": "2030-01-31"}, headers=me).content)
    assert len(empty) == 3   # 줄이 없어도 빈 대장
    assert [row.action for row in db.query(AuditLog).filter(AuditLog.action.in_(("view_ledger", "export_ledger"))).order_by(AuditLog.id)] == ["view_ledger", "export_ledger", "export_ledger", "export_ledger"]
    assert client.get("/api/exports/ledger", params={"start": "2026-09-30", "end": "2026-09-01"}, headers=me).status_code == 422
    assert client.get("/api/exports/ledger", params={"start": "2025-01-01", "end": "2026-09-01"}, headers=me).status_code == 422   # 1년 넘는 기간


def test_ledger_submitted_marks_until_and_can_be_cleared(client, login_as, db):
    me = login_as("test@school.kr")
    assert client.post("/api/exports/ledger/submitted", json={"until": "2026-09-30"}, headers=me).json() == {"ledger_until": "2026-09-30"}
    assert ledger(client, me, "2026-10-01", "2026-10-31")["ledger_until"] == "2026-09-30"
    assert ledger(client, login_as("other@school.kr"), "2026-10-01", "2026-10-31")["ledger_until"] is None   # 상담사마다
    assert client.post("/api/exports/ledger/submitted", json={"until": None}, headers=me).json() == {"ledger_until": None}
    assert [row.detail for row in db.query(AuditLog).filter(AuditLog.action == "mark_ledger").order_by(AuditLog.id)] == ["2026-09-30", "지움"]


# ── 위기 학생 명단 ──────────────────────────────────────
def test_crisis_list_members_order_and_contacts(client, login_as, db):
    """관심군 · 자살위험 · 진행 중 케이스 주의 이상인 내 학생만, 위기 → 주의 → 자살위험 → 우선관리군 → 일반관리군 순. 연락처 · 보호자 · 연계기관 · 마지막 상담(학생 회기)이 실린다"""
    me = login_as("test@school.kr")
    a07 = db.query(Student).filter(Student.name == "강하루").one()        # 위기 · 진행 중
    a07.suicide_risk, a07.concern_group, a07.gender, a07.phone = True, "priority", "F", "010-0000-0107"
    a07.guardians = [{"relation": "어머니", "name": "강보라", "phone": "010-0000-1107"}, {"relation": "아버지", "name": None, "phone": "010-0000-2107"}]
    a07.agencies = [{"kind": "wee_center", "name": "○○ Wee센터", "contact": None, "phone": None, "referred_on": "2026-06-30", "note": None}]
    c11 = db.query(Student).filter(Student.name == "정우주").one()        # 케이스 없음 — 일반관리군만
    c11.concern_group = "general"
    db.commit()
    # 3-2-12 서도담 주의 · 진행 중, 1-2-09 임시우 관찰(안 듦), 3-3-21 류한결 종결(안 듦), 문소율은 남의 학생

    body = client.get("/api/exports/crisis", headers=me).json()

    rows = body["rows"]
    assert [(row["name"], row["risk"], row["concern"], row["suicide_risk"], row["status"]) for row in rows] == [
        ("강하루", "위기", "우선관리군", True, "상담 진행중"), ("서도담", "주의", None, False, "상담 진행중"), ("정우주", None, "일반관리군", False, None)]
    haru = rows[0]
    assert (haru["display_code"], haru["gender"], haru["phone"], haru["guardians"], haru["agencies"]) == ("2-1-07", "여", "010-0000-0107", "어머니 강보라 010-0000-1107 / 아버지 010-0000-2107", "Wee센터 ○○ Wee센터 (2026-06-30)")
    assert haru["last_note_at"] == "2026-08-12T14:00:00" and haru["case_id"] is not None   # 시드 일지 가운데 가장 늦은 학생 회기
    assert rows[2]["last_note_at"] is None and rows[2]["guardians"] == ""
    assert client.get("/api/exports/crisis", headers=login_as("other@school.kr")).json()["rows"][0]["name"] == "문소율"
    assert db.query(AuditLog).filter(AuditLog.action == "view_crisis").count() == 2


def test_crisis_file(client, login_as, db):
    me = login_as("test@school.kr")
    response = client.post("/api/exports/crisis/file", headers=me)
    assert response.status_code == 200 and response.headers["content-disposition"].startswith('attachment; filename="crisis_')
    lines = sheet_rows(response.content)
    assert lines[0][0].startswith("위기 학생 명단 (") and lines[0][0].endswith(", 테스트상담사)") and lines[2] == CRISIS_COLUMNS
    assert [line[2] for line in lines[3:]] == ["강하루", "서도담"] and lines[3][6] == "위기" and lines[3][5] is None   # 시드: 자살위험 없음 → 빈칸
    assert db.query(AuditLog).filter(AuditLog.action == "export_crisis").count() == 1


def test_ledger_and_crisis_require_login(client):
    assert client.get("/api/exports/ledger", params={"start": "2026-09-01", "end": "2026-09-30"}).status_code == 401
    assert client.post("/api/exports/ledger/file", json={"start": "2026-09-01", "end": "2026-09-30"}).status_code == 401
    assert client.post("/api/exports/ledger/submitted", json={"until": None}).status_code == 401
    assert client.get("/api/exports/crisis").status_code == 401
    assert client.post("/api/exports/crisis/file").status_code == 401
