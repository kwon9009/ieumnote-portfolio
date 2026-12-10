"""학교 설정 (F14-a, 결정 78): 기본값(가이드 p.129 값 · 2학기 9월 1일 · 7교시), 학교 공용 저장(다른 상담사에게도 같다 · 누가 언제 · 접속기록),
뜻이 틀린 값은 422, 내 나이스 값은 나만(파일의 상담분류 · 상담사소속), Wee 설치 구분은 학교 것, 대장의 '(학교)-학년-반'은 학교 이름이 있으면 앞에 붙는다."""
from io import BytesIO

from openpyxl import load_workbook

from app.models import AuditLog, SchoolSetting

FULL = {"kind": "student", "content": "회기", "method": "in_person", "minutes": 45, "neis_type": "학업"}
DEFAULT_PERIODS = ["09:00", "09:55", "10:50", "11:45", "13:30", "14:25", "15:20"]
SCHOOL = {"name": "이음중학교", "wee": "Wee센터", "second_term_from": "08-25", "periods": ["08:50", "09:45", "10:40", "11:35", "13:20", "14:15"]}


def settings(client, headers):
    response = client.get("/api/settings", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def put_school(client, headers, body):
    return client.put("/api/settings/school", json=body, headers=headers)


def case_of(client, headers, code):
    return next(row for row in client.get("/api/students", headers=headers).json() if row["display_code"] == code)


def note(client, headers, case_id, held_at, **body):
    response = client.post(f"/api/cases/{case_id}/notes", json={**FULL, "held_at": held_at, **body}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def neis_first_row(client, headers):
    response = client.post("/api/exports/neis/file", json={"start": "2026-09-01", "end": "2026-09-30"}, headers=headers)
    assert response.status_code == 200, response.text
    return [cell.value for cell in load_workbook(BytesIO(response.content)).active[2]]


def test_defaults_when_nothing_is_saved(client, login_as):
    """저장한 것이 없으면 기본값 — 이름 빈칸, Wee클래스, 2학기 9월 1일, 7교시, 내 값은 전문상담 · 전문상담교사, 보기는 가이드 값. 로그인 없이는 401"""
    me = login_as("test@school.kr")
    got = settings(client, me)
    assert got["school"] == {"name": "", "wee": "Wee클래스", "second_term_from": "09-01", "periods": DEFAULT_PERIODS, "updated_at": None, "updated_by": None, "seal": None}   # seal: 직인 그림은 처음에 없다(F25-q)
    assert got["me"] == {"neis_category": "전문상담", "neis_affiliation": "전문상담교사"}
    assert got["options"] == {"category": ["전문상담", "순회상담"], "wee": ["Wee클래스", "Wee센터"], "affiliation": ["전문상담교사", "전문상담사", "임상심리사"]}
    assert client.get("/api/settings").status_code == 401


def test_school_settings_are_shared_and_logged(client, login_as, db):
    """학교 설정은 한 줄(id 1) — 다른 상담사가 열어도 같고, 누가 언제 고쳤는지 남는다. 이름은 양끝 공백을 뗀다. 접속기록 edit_settings"""
    me = login_as("test@school.kr")
    saved = put_school(client, me, {**SCHOOL, "name": "  이음중학교 "})
    assert saved.status_code == 200, saved.text
    school = saved.json()["school"]
    assert (school["name"], school["wee"], school["second_term_from"], school["periods"], school["updated_by"]) == ("이음중학교", "Wee센터", "08-25", SCHOOL["periods"], "테스트상담사")
    assert school["updated_at"] is not None
    other = login_as("other@school.kr")
    assert settings(client, other)["school"] == school
    assert db.query(SchoolSetting).count() == 1
    again = put_school(client, other, {**SCHOOL, "name": "이음고등학교", "periods": ["09:00"]})
    assert again.status_code == 200 and again.json()["school"]["name"] == "이음고등학교" and again.json()["school"]["periods"] == ["09:00"]
    assert db.query(SchoolSetting).count() == 1 and settings(client, me)["school"]["updated_by"] == "다른상담사"
    logs = [(row.action, row.target_type, row.detail) for row in db.query(AuditLog).filter(AuditLog.action == "edit_settings").order_by(AuditLog.id)]
    assert logs == [("edit_settings", "settings", "학교 설정"), ("edit_settings", "settings", "학교 설정")]


def test_bad_school_values_are_422(client, login_as):
    """달력에 없는 날 · 1학기 안의 2학기 시작일 · 교시 거꾸로 · 11교시 · 보기 밖의 Wee · 틀린 시각 모양은 422 — 저장되지 않는다"""
    me = login_as("test@school.kr")
    for body, words in [
        ({**SCHOOL, "second_term_from": "02-30"}, "달력에 없는"),
        ({**SCHOOL, "second_term_from": "03-01"}, "3월 2일부터"),
        ({**SCHOOL, "second_term_from": "13-01"}, "달력에 없는"),
        ({**SCHOOL, "periods": ["09:00", "09:00"]}, "앞 교시보다"),
        ({**SCHOOL, "periods": ["09:00", "24:00"]}, "올바르지"),
    ]:
        response = put_school(client, me, body)
        assert response.status_code == 422 and words in response.json()["detail"], (body, response.text)
    assert put_school(client, me, {**SCHOOL, "periods": [f"{8 + i:02d}:00" for i in range(11)]}).status_code == 422
    assert put_school(client, me, {**SCHOOL, "periods": []}).status_code == 422
    assert put_school(client, me, {**SCHOOL, "periods": ["9:00"]}).status_code == 422
    assert put_school(client, me, {**SCHOOL, "wee": "위클래스"}).status_code == 422
    assert put_school(client, me, {**SCHOOL, "name": "가" * 61}).status_code == 422
    assert settings(client, me)["school"]["name"] == ""


def test_my_values_and_school_wee_go_into_the_neis_file(client, login_as):
    """나이스 파일의 상담분류 · 상담사소속은 내 값(다른 상담사는 그대로 기본값), Wee설치여부는 학교 설정. 보기 밖의 상담분류 · 빈 소속은 422"""
    me = login_as("test@school.kr")
    case_id = case_of(client, me, "2-1-07")["latest_case"]["id"]
    note(client, me, case_id, "2026-09-01T14:00:00")
    first = neis_first_row(client, me)
    assert (first[0], first[1], first[14]) == ("전문상담", "Wee클래스", "전문상담교사")   # 기본 — 가이드 p.129 예시

    mine = client.put("/api/settings/me", json={"neis_category": "순회상담", "neis_affiliation": " 전문상담사 "}, headers=me)
    assert mine.status_code == 200 and mine.json()["me"] == {"neis_category": "순회상담", "neis_affiliation": "전문상담사"}
    assert put_school(client, me, SCHOOL).status_code == 200
    first = neis_first_row(client, me)
    assert (first[0], first[1], first[14]) == ("순회상담", "Wee센터", "전문상담사")
    other = login_as("other@school.kr")
    assert settings(client, other)["me"] == {"neis_category": "전문상담", "neis_affiliation": "전문상담교사"}
    assert client.put("/api/settings/me", json={"neis_category": "Wee클래스", "neis_affiliation": "전문상담사"}, headers=me).status_code == 422
    assert client.put("/api/settings/me", json={"neis_category": "전문상담", "neis_affiliation": " "}, headers=me).status_code == 422
    assert client.post("/api/exports/neis/file", json={"start": "2026-09-01", "end": "2026-09-30", "values": {"category": "전문상담"}}, headers=me).status_code == 200   # 옛 화면이 보내던 값은 무시


def test_ledger_seat_carries_the_school_name(client, login_as):
    """대장의 '(학교)-학년-반' — 학교 이름이 비어 있으면 '2-1', 있으면 '이음중학교-2-1'(화면 줄과 엑셀이 같다)"""
    me = login_as("test@school.kr")
    case_id = case_of(client, me, "2-1-07")["latest_case"]["id"]
    note(client, me, case_id, "2026-09-01T14:00:00")
    rows = client.get("/api/exports/ledger", params={"start": "2026-09-01", "end": "2026-09-30"}, headers=me).json()["rows"]
    assert [row["seat"] for row in rows] == ["2-1"]
    assert put_school(client, me, SCHOOL).status_code == 200
    rows = client.get("/api/exports/ledger", params={"start": "2026-09-01", "end": "2026-09-30"}, headers=me).json()["rows"]
    assert [row["seat"] for row in rows] == ["이음중학교-2-1"]
    sheet = load_workbook(BytesIO(client.post("/api/exports/ledger/file", json={"start": "2026-09-01", "end": "2026-09-30"}, headers=me).content)).active
    assert [cell.value for cell in sheet[4]][3] == "이음중학교-2-1"   # 1 제목 · 2 빈 줄 · 3 열 이름 · 4 첫 줄
