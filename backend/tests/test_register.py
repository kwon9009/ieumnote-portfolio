"""학생 등록 (4-9-b, F18-g): 한 명 등록(= 내 담당, 결정 93) · 고치기 · CSV 명단 · 전교생 명단, 그리고 명단의 학생에게 첫 행동을 하면 자동 담당(결정 17)."""
from datetime import date, datetime, time, timedelta

import pytest

from app.core.clock import current_school_year, now_kst
from app.models import AuditLog, Counselor, Student
from app.services.builtin_assessments import sync_builtin_assessments


@pytest.fixture(autouse=True)
def builtin_assessments(db):
    """검사 시작 시험에 PHQ-A가 있어야 한다 — test_alerts와 같은 준비."""
    sync_builtin_assessments(db)
    db.commit()

ME = "test@school.kr"
NO_LINKS = {"linked": 0, "to_confirm": [], "graduating": None, "graduated": 0}  # 명단 올리기 응답의 잇기 칸 (F25-n): 지난해 학생이 없는 명단에서는 늘 이 값
OTHER = "other@school.kr"


def my_codes(client, headers):
    return [row["display_code"] for row in client.get("/api/students", headers=headers).json()]


def csv_file(text: str, encoding: str = "utf-8-sig") -> dict:
    """업로드 칸 모양 — 엑셀이 저장한 CSV처럼 글자를 바이트로."""
    return {"file": ("명단.csv", text.encode(encoding), "text/csv")}


def student_named(db, name: str) -> Student:
    db.expire_all()
    return db.query(Student).filter_by(name=name).one()


def add_unassigned(db, name: str, seat: str) -> int:
    """담당 없는 학생(CSV 명단으로 올린 것과 같은 상태)을 하나 넣고 번호를 돌려준다."""
    grade, class_no, number = (int(part) for part in seat.split("-"))
    student = Student(name=name, school_year=current_school_year(), grade=grade, class_no=class_no, number=number, counselor_id=None)
    db.add(student)
    db.commit()
    return student.id


def counselor_id_of(db, email: str) -> int:
    return db.query(Counselor).filter_by(email=email).one().id


# ── 한 명 등록 ─────────────────────────────────────────────

def test_create_student_makes_them_mine_right_away(client, login_as, db):
    """한 명 등록 (F18-g, 결정 93) — 이름은 앞뒤 공백을 떼고, 학년도를 비우면 올해, 등록한 상담사의 담당이라 바로 내 표에 들어온다. 다른 상담사에겐 404."""
    me, other = login_as(ME), login_as(OTHER)

    response = client.post("/api/students", json={"name": " 김새벽 ", "grade": 1, "class_no": 1, "number": 3, "birth_date": "2013-04-02"}, headers=me)

    assert response.status_code == 201, response.text
    body = response.json()
    assert (body["display_code"], body["name"], body["grade"], body["school_year"], body["class_no"], body["number"], body["birth_date"], body["counselor_name"], body["is_mine"]) \
        == ("1-1-03", "김새벽", 1, current_school_year(), 1, 3, "2013-04-02", "테스트상담사", True)
    assert "1-1-03" in my_codes(client, me)
    row = next(r for r in client.get("/api/students", headers=me).json() if r["display_code"] == "1-1-03")
    assert (row["school_year"], row["gender"], row["concern_group"], row["suicide_risk"], row["latest_case"]) == (current_school_year(), None, None, False, None)
    log = db.query(AuditLog).filter(AuditLog.action == "create_student").one()
    assert (log.counselor_id, log.target_type, log.target_id) == (counselor_id_of(db, ME), "student", body["id"])
    assert db.query(AuditLog).filter(AuditLog.action == "claim_student").count() == 0  # 새 줄은 처음부터 내 학생 — 담당이 '된' 기록이 아니다
    assert client.get(f"/api/students/{body['id']}", headers=other).status_code == 404


INTAKE = {
    "gender": "F", "concern_group": "priority", "suicide_risk": True, "consent_at": "2026-03-05", "consent_by": "guardian",
    "phone": "010-0000-0103", "guardians": [{"relation": "어머니", "name": "김보라", "phone": "010-0000-1103"}],
    "agencies": [{"kind": "wee_center", "name": "교육지원청 Wee센터", "contact": None, "phone": None, "referred_on": "2026-04-01", "note": None}],
    "memo": "보호자 연락은 저녁에", "recording_consent_at": "2026-03-05", "recording_consent_note": "수퍼비전용",
}


def test_create_takes_the_student_info_fields_too(client, login_as, db):
    """등록 양식은 학생 정보 창과 같은 칸을 다 받는다 (F18-g): 성별 · 정서행동특성검사 · 상담 동의 · 연락처 묶음 · 메모 · 녹음 동의가 저장되고 응답과 목록 줄에 실린다."""
    me = login_as(ME)

    response = client.post("/api/students", json={"name": "김새벽", "grade": 1, "class_no": 1, "number": 3, "birth_date": "2013-04-02", **INTAKE}, headers=me)

    assert response.status_code == 201, response.text
    body = response.json()
    assert {key: body[key] for key in INTAKE} == INTAKE
    row = next(r for r in client.get("/api/students", headers=me).json() if r["display_code"] == "1-1-03")
    assert (row["gender"], row["concern_group"], row["suicide_risk"], row["consent_at"]) == ("F", "priority", True, "2026-03-05")
    stored = student_named(db, "김새벽")
    assert (stored.gender, stored.concern_group, stored.suicide_risk, stored.phone, stored.memo) == ("F", "priority", True, "010-0000-0103", "보호자 연락은 저녁에")


def test_create_rejects_a_consent_that_breaks_the_rule_and_writes_nothing(client, login_as, db):
    """등록 때의 상담 동의도 고치기와 같은 규칙 (P5-6): 만 14세 미만의 '학생 본인' 동의는 422 — 학생 줄도 만들지 않는다."""
    me = login_as(ME)

    response = client.post("/api/students", json={"name": "김새벽", "grade": 1, "class_no": 1, "number": 3, "birth_date": "2018-04-02",
                                                  "consent_at": "2026-03-05", "consent_by": "student"}, headers=me)

    assert response.status_code == 422
    assert "보호자" in response.json()["detail"]
    assert db.query(Student).filter_by(name="김새벽").count() == 0


def test_create_on_a_roster_seat_with_the_same_name_registers_that_student(client, login_as, db):
    """명단(CSV)으로만 올라온 학생의 자리에 같은 이름으로 등록하면 새 줄 대신 그 학생이 내 담당이 되고 칸이 채워진다 (F18-g, 결정 93).
    공백만 다른 이름('홍 길동')도 같은 학생. 담당이 된 기록(claim_student)과 고친 기록(update_student)이 남고, 다른 상담사에겐 404."""
    me, other = login_as(ME), login_as(OTHER)
    free_id = add_unassigned(db, "홍길동", "1-1-09")

    response = client.post("/api/students", json={"name": "홍 길동", "grade": 1, "class_no": 1, "number": 9, "gender": "M", "concern_group": "general"}, headers=me)

    assert response.status_code == 201, response.text
    body = response.json()
    assert (body["id"], body["name"], body["is_mine"], body["counselor_name"], body["gender"], body["concern_group"]) == (free_id, "홍 길동", True, "테스트상담사", "M", "general")
    assert db.query(Student).filter_by(school_year=current_school_year(), grade=1, class_no=1, number=9).count() == 1
    assert "1-1-09" in my_codes(client, me)
    assert client.get(f"/api/students/{free_id}", headers=other).status_code == 404
    actions = [(log.action, log.target_id) for log in db.query(AuditLog).filter(AuditLog.target_type == "student", AuditLog.target_id == free_id).order_by(AuditLog.id)]
    assert actions == [("claim_student", free_id), ("update_student", free_id)]


def test_create_on_a_seat_that_is_already_mine_or_someone_elses_is_409(client, login_as, db):
    """같은 이름이라도 이미 내 학생이면 '이미 등록한 학생', 다른 계정의 학생이면 '이미 있는 자리'라고만(이름도 담당도 알리지 않는다, F25-j) — 둘 다 409이고 아무것도 바뀌지 않는다."""
    me = login_as(ME)

    mine = client.post("/api/students", json={"name": "강하루", "grade": 2, "class_no": 1, "number": 7}, headers=me)
    others = client.post("/api/students", json={"name": "문소율", "grade": 1, "class_no": 1, "number": 2}, headers=me)

    assert (mine.status_code, mine.json()["detail"]) == (409, "이미 등록한 학생입니다: 강하루 2-1-07")
    renamed = client.post("/api/students", json={"name": "다른이름", "grade": 1, "class_no": 1, "number": 2}, headers=me)  # 그 자리에 다른 이름으로
    assert (others.status_code, others.json()["detail"]) == (409, "이미 있는 자리입니다.")
    assert (renamed.status_code, renamed.json()["detail"]) == (409, "이미 있는 자리입니다.")
    assert db.query(AuditLog).filter(AuditLog.action.in_(["create_student", "claim_student", "update_student"])).count() == 0


def test_create_rejects_a_taken_seat_but_allows_the_same_seat_next_year(client, login_as):
    """같은 학년도의 같은 자리는 409 — 누구인지 알려 준다(명단은 교내에서 비밀이 아니다). 다음 학년도의 같은 자리는 다른 학생."""
    me = login_as(ME)

    taken = client.post("/api/students", json={"name": "다른이", "grade": 2, "class_no": 1, "number": 7}, headers=me)
    next_year = client.post("/api/students", json={"name": "다른이", "grade": 2, "class_no": 1, "number": 7, "school_year": current_school_year() + 1}, headers=me)

    assert (taken.status_code, taken.json()["detail"]) == (409, "이미 있는 자리입니다: 강하루 2-1-07")
    assert next_year.status_code == 201


@pytest.mark.parametrize("body", [
    {"name": "김새벽", "grade": 7, "class_no": 1, "number": 3},            # 학년 범위 밖
    {"name": "   ", "grade": 1, "class_no": 1, "number": 3},              # 이름 비어 있음
    {"name": "김새벽", "grade": 1, "class_no": 1, "number": 0},            # 번호 범위 밖
    {"name": "김새벽", "grade": 1, "class_no": 1, "number": 3, "birth_date": "2035-01-01"},  # 미래의 생년월일
    {"name": "김새벽", "grade": 1, "class_no": 1, "number": 3, "school_year": 26},           # 두 자리 학년도
])
def test_create_rejects_bad_values(client, login_as, body):
    assert client.post("/api/students", json=body, headers=login_as(ME)).status_code == 422


def test_create_requires_login(client):
    assert client.post("/api/students", json={"name": "김새벽", "grade": 1, "class_no": 1, "number": 3}).status_code == 401


# ── 고치기 ─────────────────────────────────────────────────

def test_update_student_name_seat_and_birth_date(client, login_as, db):
    """보낸 칸만 바뀐다. 자리를 옮기면 코드도 바뀐다. 생년월일에 null을 보내면 비운다."""
    me = login_as(ME)
    uju = student_named(db, "정우주")

    renamed = client.patch(f"/api/students/{uju.id}", json={"name": "정우주2", "birth_date": "2012-09-09"}, headers=me)
    moved = client.patch(f"/api/students/{uju.id}", json={"number": 12, "birth_date": None}, headers=me)

    assert (renamed.status_code, renamed.json()["name"], renamed.json()["display_code"], renamed.json()["birth_date"]) == (200, "정우주2", "2-3-11", "2012-09-09")
    assert (moved.status_code, moved.json()["name"], moved.json()["display_code"], moved.json()["birth_date"]) == (200, "정우주2", "2-3-12", None)
    assert db.query(AuditLog).filter(AuditLog.action == "update_student", AuditLog.target_id == uju.id).count() == 2


def test_update_rejects_moving_onto_a_taken_seat(client, login_as, db):
    me = login_as(ME)
    uju = student_named(db, "정우주")

    response = client.patch(f"/api/students/{uju.id}", json={"grade": 2, "class_no": 1, "number": 7}, headers=me)

    assert (response.status_code, response.json()["detail"]) == (409, "이미 있는 자리입니다: 강하루 2-1-07")
    assert student_named(db, "정우주").display_code == "2-3-11"  # 그대로


def test_update_of_someone_elses_student_is_404_but_unassigned_is_allowed(client, login_as, db):
    """남의 담당 학생은 없는 것처럼 404. 담당 없는 학생은 고칠 수 있지만, 고치는 것만으로 담당이 되지는 않는다."""
    me = login_as(ME)
    others = student_named(db, "문소율")  # 다른 상담사의 학생
    free_id = add_unassigned(db, "홍길동", "1-1-09")

    denied = client.patch(f"/api/students/{others.id}", json={"name": "바꿈"}, headers=me)
    fixed = client.patch(f"/api/students/{free_id}", json={"name": "홍길똥"}, headers=me)

    assert denied.status_code == 404 and student_named(db, "문소율").name == "문소율"
    assert (fixed.status_code, fixed.json()["name"], fixed.json()["counselor_name"], fixed.json()["is_mine"]) == (200, "홍길똥", None, False)


# ── CSV 일괄 등록 ───────────────────────────────────────────

CSV = (
    "학년도,학년,반,번호,이름,생년월일,성별\n"                   # 생년월일 · 성별 열은 읽지 않고 넘어간다 (결정 61)
    f"{current_school_year()},1,1,1,김새벽,2013-04-02,여\n"   # 새 학생 — 담당 없이 들어간다
    ",2,1,7,강하루,,남\n"                                       # 이미 있는 자리 · 같은 이름 (학년도 비움 = 올해) — 건너뜀
    f"{current_school_year()},3,2,12,다른이,,남\n"              # 이미 있는 자리 · 다른 이름 — 겹침으로 알려 주고 쓰지 않는다
)


def test_csv_import_adds_skips_and_reports_conflicts(client, login_as, db):
    me = login_as(ME)
    before = db.query(Student).count()

    response = client.post("/api/students/csv", files=csv_file(CSV), headers=me)

    assert response.status_code == 200, response.text
    assert response.json() == {"school_years": [current_school_year()], "added": 1, "skipped": 1,
                               "conflicts": [{"line": 4, "display_code": "3-2-12", "name": "다른이", "existing_name": "서도담", "kind": "seat", "previous_code": None}], **NO_LINKS}
    added = student_named(db, "김새벽")
    assert (added.display_code, added.birth_date, added.counselor_id) == ("1-1-01", None, None)  # 담당 없음 (결정 17) · 생년월일 열은 읽지 않는다 (결정 61)
    assert student_named(db, "서도담").name == "서도담"  # 겹친 줄은 덮어쓰지 않는다
    assert db.query(Student).count() == before + 1
    assert "1-1-01" not in my_codes(client, me)  # 담당이 없으니 내 표엔 아직 없다
    assert db.query(AuditLog).filter(AuditLog.action == "import_students").count() == 1


def test_csv_reads_cp949_and_header_aliases_in_any_order(client, login_as, db):
    """윈도우 엑셀의 기본 CSV(CP949), '성명' 머리글, '2026학년도' 같은 글자, 칸 순서 뒤바뀜 — 전부 읽는다."""
    text = f"성명,번호,반,학년,학년도\n이한결,04,1,1,{current_school_year()}학년도\n박서준,5,1,1,\n"

    response = client.post("/api/students/csv", files=csv_file(text, encoding="cp949"), headers=login_as(ME))

    assert response.status_code == 200, response.text
    assert response.json() == {"school_years": [current_school_year()], "added": 2, "skipped": 0, "conflicts": [], **NO_LINKS}
    assert student_named(db, "이한결").display_code == "1-1-04" and student_named(db, "박서준").school_year == current_school_year()


def test_csv_with_a_bad_row_writes_nothing_and_names_the_lines(client, login_as, db):
    """틀린 줄이 하나라도 있으면 아무것도 넣지 않는다 — 줄 번호와 이유를 돌려준다. 파일 안에서 겹치는 자리도 잡는다."""
    text = ("학년,반,번호,이름\n"
            "1,1,1,김새벽\n"      # 2줄 — 멀쩡
            "9,1,2,이한결\n"      # 3줄 — 학년 범위 밖
            "1,1,3,\n"            # 4줄 — 이름 없음
            "1,1,1,박서준\n")     # 5줄 — 2줄과 같은 자리
    before = db.query(Student).count()

    response = client.post("/api/students/csv", files=csv_file(text), headers=login_as(ME))

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert "3줄" in detail and "4줄" in detail and "5줄" in detail and "2줄과 같은 자리" in detail
    assert db.query(Student).count() == before


def test_csv_without_the_required_headers_is_rejected(client, login_as):
    response = client.post("/api/students/csv", files=csv_file("이름,나이\n김새벽,13\n"), headers=login_as(ME))

    assert response.status_code == 422 and "학년" in response.json()["detail"]


# ── 전교생 찾기 ─────────────────────────────────────────────

def test_roster_lists_everyone_this_year_with_their_counselor(client, login_as, db):
    """전교생 찾기: 내 학생과 담당 없는 학생이 자리순으로. 다른 계정의 학생(문소율 1-1-02)은 없다 (F25-j, 결정 150). q는 이름 또는 자리의 일부."""
    me = login_as(ME)
    add_unassigned(db, "홍길동", "1-1-09")

    everyone = client.get("/api/students/roster", headers=me).json()
    by_name = client.get("/api/students/roster", params={"q": "강"}, headers=me).json()
    by_seat = client.get("/api/students/roster", params={"q": "2-1"}, headers=me).json()

    assert [(row["display_code"], row["name"], row["counselor_name"], row["is_mine"]) for row in everyone] == [
        ("1-1-09", "홍길동", None, False), ("1-2-09", "임시우", "테스트상담사", True),
        ("2-1-07", "강하루", "테스트상담사", True), ("2-3-11", "정우주", "테스트상담사", True), ("3-2-12", "서도담", "테스트상담사", True),
        ("3-3-21", "류한결", "테스트상담사", True)]
    assert [row["name"] for row in by_name] == ["강하루"]
    assert [row["display_code"] for row in by_seat] == ["2-1-07"]
    assert client.get("/api/students/roster", params={"q": "문소율"}, headers=me).json() == []  # 이름으로 찾아도 없다
    assert [row["name"] for row in client.get("/api/students/roster", headers=login_as(OTHER)).json()] == ["문소율", "홍길동"]  # 그 계정에는 자기 학생과 담당 없는 학생
    assert db.query(AuditLog).filter(AuditLog.action.like("%roster%")).count() == 0  # 점수가 없는 명단 — 열람 기록 없음


def test_roster_rows_carry_no_sensitive_fields(client, login_as, db):
    """열람 기록 없이 가는 명단이라 누구인지 · 자리 · 담당만 — 담당 없는 학생의 관심군 · 자살위험 · 동의 · 나이는 실리지 않는다 (F4-1)."""
    me = login_as(ME)
    free = db.get(Student, add_unassigned(db, "홍길동", "1-1-09"))  # 명단에만 있는 학생
    free.concern_group, free.suicide_risk, free.birth_date = "priority", True, date(2013, 4, 2)
    db.commit()

    rows = client.get("/api/students/roster", headers=me).json()

    assert len(rows) == 6  # 내 학생 다섯과 담당 없는 학생 하나. 다른 계정의 학생은 없다 (F25-j)
    assert all(set(row) == {"id", "display_code", "name", "grade", "class_no", "counselor_name", "is_mine", "status"} for row in rows)   # 학적은 자리와 같은 행정 정보 (F25-m)


# ── 담당 없는 학생 (F4-2-b) ───────────────────────────────

def test_the_unassigned_list_is_gone(client, login_as, db):
    """'담당 없음' 목록과 수 주소는 없다 (F18-g, 결정 93) — 명단에만 있는 학생은 학생 목록에도, 어느 수에도 실리지 않는다. 'unassigned'는 학생 번호가 아니다."""
    me = login_as(ME)
    add_unassigned(db, "홍길동", "1-1-09")

    assert client.get("/api/students/unassigned", headers=me).status_code == 422  # 학생 번호 자리에 글자 — 주소가 없다
    assert client.get("/api/students/unassigned/counts", headers=me).status_code == 404
    assert "1-1-09" not in my_codes(client, me)


# ── 첫 행동 때 자동 담당 (결정 17) ─────────────────────────────

def test_intake_claims_an_unassigned_student_and_hides_them_from_others(client, login_as, db):
    """담당 없는 학생은 누구나 열 수 있지만, 내가 접수하는 순간 내 학생이 된다 — 그 뒤로 다른 상담사에겐 404."""
    me, other = login_as(ME), login_as(OTHER)
    free_id = add_unassigned(db, "홍길동", "1-1-09")

    assert client.get(f"/api/students/{free_id}/runs", headers=me).status_code == 200  # 담당 없음 — 둘 다 열 수 있다
    assert client.get(f"/api/students/{free_id}/runs", headers=other).status_code == 200
    opened = client.post(f"/api/students/{free_id}/cases", json={}, headers=me)

    assert opened.status_code == 201, opened.text
    assert student_named(db, "홍길동").counselor_id == counselor_id_of(db, ME)
    assert "1-1-09" in my_codes(client, me) and "1-1-09" not in my_codes(client, other)
    assert client.get(f"/api/students/{free_id}/runs", headers=other).status_code == 404
    assert client.post(f"/api/students/{free_id}/cases", json={}, headers=other).status_code == 404


def test_starting_a_test_claims_an_unassigned_student(client, login_as, db):
    me = login_as(ME)
    free_id = add_unassigned(db, "홍길동", "1-1-09")

    started = client.post("/api/runs", json={"student_id": free_id, "assessment_id": "phq_a", "mode": "onscreen"}, headers=me)

    assert started.status_code == 201, started.text
    assert student_named(db, "홍길동").counselor_id == counselor_id_of(db, ME)


def test_adding_a_schedule_claims_an_unassigned_student(client, login_as, db):
    me = login_as(ME)
    free_id = add_unassigned(db, "홍길동", "1-1-09")
    tomorrow = datetime.combine(now_kst().date() + timedelta(days=1), time(14))

    added = client.post("/api/schedule", json={"kind": "student", "starts_at": tomorrow.isoformat(), "student_id": free_id}, headers=me)

    assert added.status_code == 201, added.text
    assert student_named(db, "홍길동").counselor_id == counselor_id_of(db, ME)


def test_someone_elses_student_stays_hidden_at_every_door(client, login_as, db):
    """남의 담당 학생은 접수 · 검사 시작 · 일정 추가 · 고치기 · 이력 어디서도 404 — 담당 넓히기가 남의 학생까지 열지 않는다."""
    me = login_as(ME)
    others_id = student_named(db, "문소율").id
    tomorrow = datetime.combine(now_kst().date() + timedelta(days=1), time(14))

    assert client.post(f"/api/students/{others_id}/cases", json={}, headers=me).status_code == 404
    assert client.post("/api/runs", json={"student_id": others_id, "assessment_id": "phq_a", "mode": "onscreen"}, headers=me).status_code == 404
    assert client.post("/api/schedule", json={"kind": "student", "starts_at": tomorrow.isoformat(), "student_id": others_id}, headers=me).status_code == 404
    assert client.patch(f"/api/students/{others_id}", json={"name": "바꿈"}, headers=me).status_code == 404
    assert client.get(f"/api/students/{others_id}/runs", headers=me).status_code == 404
    assert student_named(db, "문소율").counselor_id == counselor_id_of(db, OTHER)  # 그대로 남의 학생


def test_roster_seat_query_compares_numbers_not_letters(client, login_as, db):
    """'2-1'은 2학년 1반 — 10반(2-10-05)은 안 잡힌다. '2-1-7'도 2-1-07을 찾고, '2'는 2학년 전체."""
    me = login_as(ME)
    add_unassigned(db, "열반", "2-10-05")

    assert [row["display_code"] for row in client.get("/api/students/roster", params={"q": "2-1"}, headers=me).json()] == ["2-1-07"]
    assert [row["display_code"] for row in client.get("/api/students/roster", params={"q": "2-1-7"}, headers=me).json()] == ["2-1-07"]
    assert [row["display_code"] for row in client.get("/api/students/roster", params={"q": "2"}, headers=me).json()] == ["2-1-07", "2-3-11", "2-10-05"]


def test_roster_shows_one_school_year_and_moving_a_student_to_next_year_hides_them(client, login_as, db):
    """전교생 찾기는 한 학년도만(비우면 올해). 학년도를 바꾼 학생은 올해 명단에서 빠지고 ?year=로 보인다."""
    me = login_as(ME)
    uju = student_named(db, "정우주")
    next_year = current_school_year() + 1

    assert client.patch(f"/api/students/{uju.id}", json={"school_year": next_year}, headers=me).status_code == 200
    this_year = [row["name"] for row in client.get("/api/students/roster", headers=me).json()]
    later = [row["name"] for row in client.get("/api/students/roster", params={"year": next_year}, headers=me).json()]

    assert "정우주" not in this_year and later == ["정우주"]


def test_unassigned_student_schedule_list_is_visible_and_empty(client, login_as, db):
    free_id = add_unassigned(db, "홍길동", "1-1-09")

    response = client.get(f"/api/students/{free_id}/schedule", headers=login_as(ME))

    assert (response.status_code, response.json()) == (200, [])


def test_claims_are_recorded(client, login_as, db):
    """검사 시작 · 일정 추가로 담당이 된 것도 기록(claim_student)에 남는다 — 담당은 모든 접근의 문이라 누가 언제 됐는지 되짚을 수 있어야 한다."""
    me = login_as(ME)
    by_run = add_unassigned(db, "홍길동", "1-1-09")
    by_schedule = add_unassigned(db, "홍길순", "1-1-10")
    tomorrow = datetime.combine(now_kst().date() + timedelta(days=1), time(14))

    client.post("/api/runs", json={"student_id": by_run, "assessment_id": "phq_a", "mode": "onscreen"}, headers=me)
    client.post("/api/schedule", json={"kind": "student", "starts_at": tomorrow.isoformat(), "student_id": by_schedule}, headers=me)
    client.post("/api/runs", json={"student_id": by_run, "assessment_id": "gad_7", "mode": "onscreen"}, headers=me)  # 이미 내 학생 — 기록 없음

    logs = db.query(AuditLog).filter(AuditLog.action == "claim_student").order_by(AuditLog.id).all()
    assert [(log.counselor_id, log.target_type, log.target_id) for log in logs] == [(counselor_id_of(db, ME), "student", by_run), (counselor_id_of(db, ME), "student", by_schedule)]


def test_claim_loses_to_a_counselor_who_got_there_first(client, login_as, db):
    """두 상담사가 같은 순간 담당 없는 학생을 잡으면 하나만 성공 — 진 쪽은 남의 학생처럼 404이고 담당은 바뀌지 않는다."""
    from fastapi import HTTPException
    from sqlalchemy.orm import sessionmaker

    from app.deps import claim_student

    free_id = add_unassigned(db, "홍길동", "1-1-09")
    mine = db.query(Counselor).filter_by(email=ME).one()
    stale = db.get(Student, free_id)  # 이 세션은 '담당 없음'으로 읽어 두었다
    other_session = sessionmaker(bind=db.get_bind())()
    other_session.query(Student).filter(Student.id == free_id).update({"counselor_id": counselor_id_of(db, OTHER)})
    other_session.commit()
    other_session.close()

    with pytest.raises(HTTPException) as denied:
        claim_student(db, stale, mine)

    assert denied.value.status_code == 404
    db.rollback()
    assert student_named(db, "홍길동").counselor_id == counselor_id_of(db, OTHER)


def test_csv_blank_year_and_explicit_this_year_are_the_same_seat(client, login_as, db):
    """학년도를 비운 줄과 올해를 적은 줄이 같은 자리면 파일 안 겹침 — 422, 아무것도 넣지 않는다."""
    text = f"학년도,학년,반,번호,이름\n,1,1,9,홍길동\n{current_school_year()},1,1,9,홍길순\n"
    before = db.query(Student).count()

    response = client.post("/api/students/csv", files=csv_file(text), headers=login_as(ME))

    assert response.status_code == 422 and "3줄: 2줄과 같은 자리" in response.json()["detail"]
    assert db.query(Student).count() == before


def test_csv_dry_run_counts_but_writes_nothing(client, login_as, db):
    before = db.query(Student).count()

    response = client.post("/api/students/csv", params={"dry_run": 1}, files=csv_file(CSV), headers=login_as(ME))

    assert response.status_code == 200 and (response.json()["added"], response.json()["skipped"], len(response.json()["conflicts"])) == (1, 1, 1)
    assert db.query(Student).count() == before
    assert db.query(AuditLog).filter(AuditLog.action == "import_students").count() == 0


def test_csv_numbers_must_be_plain_and_the_value_is_shown(client, login_as, db):
    """'2-3' · '1.0' 같은 값은 조용히 다른 자리에 넣지 않고 그 값을 보여 주며 거절한다."""
    text = "학년,반,번호,이름\n1,2-3,1,홍길동\n1,1,7.0,홍길순\n"

    response = client.post("/api/students/csv", files=csv_file(text), headers=login_as(ME))

    detail = response.json()["detail"]
    assert response.status_code == 422 and "'2-3'" in detail and "'7.0'" in detail


def test_csv_reads_quoted_names_crlf_trailing_commas_and_a_title_row(client, login_as, db):
    """엑셀이 만드는 모양: 제목 줄 위에 하나, CRLF, 따옴표 속 쉼표, 끝의 빈 칸들. 생년월일 열은 있어도 읽지 않는다(결정 61)."""
    text = ("2026학년도 1학년 명단,,,\r\n"
            "학년,반,번호,이름,생년월일,,,\r\n"
            "1,1,9,\"홍,길동\",2013. 4. 2.,,,\r\n"
            "1,1,10,홍길순,2013-04-02 00:00:00,,,\r\n")

    response = client.post("/api/students/csv", files=csv_file(text, encoding="utf-8"), headers=login_as(ME))  # BOM 없는 UTF-8

    assert response.status_code == 200, response.text
    assert response.json()["added"] == 2
    assert (student_named(db, "홍,길동").birth_date, student_named(db, "홍길순").birth_date) == (None, None)  # 학생 정보 창에서 적는다


@pytest.mark.parametrize("data, hint", [
    (b"", "빈 파일"),
    ("학년,반,번호,이름\n".encode("utf-8-sig"), "학생 줄이 없습니다"),
    (b"PK\x03\x04" + b"\x00" * 20, "엑셀 파일"),
    (("학년,반,번호,이름\n" + "1,1,1,홍길동\n" * 3001).encode("utf-8-sig"), "3000명까지"),
    (b"a" * 1_000_001, "너무 큽니다"),
    (("학년,반,번호,이름\n1,1,1," + "가" * 200_000 + "\n").encode("utf-8-sig"), "파일 모양을 읽을 수 없습니다"),
    ("학년,반,번호,이름\n1,1,1,홍\x01길동\n".encode("utf-8-sig"), "줄바꿈 같은 글자"),
], ids=["empty", "header-only", "xlsx-bytes", "too-many-rows", "too-big", "huge-field", "control-char"])  # 짧은 이름 — 긴 자료가 시험 이름에 들어가면 윈도우 환경변수 한도(32767자)를 넘는다
def test_csv_refuses_broken_files_with_a_reason(client, login_as, db, data, hint):
    before = db.query(Student).count()

    response = client.post("/api/students/csv", files={"file": ("명단.csv", data, "text/csv")}, headers=login_as(ME))

    assert response.status_code == 422 and hint in response.json()["detail"], response.text
    assert db.query(Student).count() == before


def test_xlsx_file_name_is_refused_with_the_excel_hint(client, login_as):
    response = client.post("/api/students/csv", files={"file": ("명단.xlsx", "학년,반,번호,이름\n1,1,1,홍길동\n".encode("utf-8-sig"), "text/csv")}, headers=login_as(ME))

    assert response.status_code == 422 and "엑셀 파일" in response.json()["detail"]


def test_concern_group_is_saved_and_carried_on_every_student_shape(client, login_as, db):
    """정서행동특성검사 관심군(일반 · 우선 · 자살위험)은 학생에 붙는 별도 칸(4-9-d) — 고치면 학생 줄 · 케이스 상세 · 등록 응답에 같이 실린다."""
    me = login_as(ME)
    haru = student_named(db, "강하루")

    saved = client.patch(f"/api/students/{haru.id}", json={"concern_group": "priority", "suicide_risk": True}, headers=me)

    assert (saved.status_code, saved.json()["concern_group"], saved.json()["suicide_risk"]) == (200, "priority", True)
    row = next(r for r in client.get("/api/students", headers=me).json() if r["display_code"] == "2-1-07")
    assert (row["concern_group"], row["suicide_risk"]) == ("priority", True)
    case = client.get(f"/api/cases/{row['latest_case']['id']}", headers=me).json()
    assert (case["student"]["concern_group"], case["student"]["suicide_risk"]) == ("priority", True)
    untouched = client.patch(f"/api/students/{haru.id}", json={"name": "강하루"}, headers=me).json()  # 다른 칸만 보내면 그대로
    assert (untouched["concern_group"], untouched["suicide_risk"]) == ("priority", True)
    cleared = client.patch(f"/api/students/{haru.id}", json={"concern_group": None, "suicide_risk": False}, headers=me).json()
    assert (cleared["concern_group"], cleared["suicide_risk"]) == (None, False)
    assert client.patch(f"/api/students/{haru.id}", json={"concern_group": "high"}, headers=me).status_code == 422


def test_read_one_student_is_for_mine_or_unassigned_only(client, login_as, db):
    """학생 한 명 읽기(학생 정보 칸): 내 학생과 담당 없는 학생은 자리 · 생년월일 · 관심군까지, 남의 학생은 404. 'roster'는 학생 번호가 아니다."""
    me = login_as(ME)
    haru = student_named(db, "강하루")
    free_id = add_unassigned(db, "홍길동", "1-1-09")
    others = student_named(db, "문소율")

    mine = client.get(f"/api/students/{haru.id}", headers=me)

    assert mine.status_code == 200
    assert (mine.json()["display_code"], mine.json()["class_no"], mine.json()["number"], mine.json()["concern_group"], mine.json()["is_mine"]) == ("2-1-07", 1, 7, None, True)
    assert client.get(f"/api/students/{free_id}", headers=me).json()["counselor_name"] is None
    assert client.get(f"/api/students/{others.id}", headers=me).status_code == 404
    assert client.get("/api/students/roster", headers=me).status_code == 200  # 학생 번호 주소에 가려지지 않는다


# ── 연락처 묶음 (F9-a2-②, 결정 54): 학생 연락처 · 보호자(여러 명) · 연계기관 이력 — 전부 암호 칸, 학생 정보 창에서만(CSV는 읽지 않는다, 결정 61) ──────────
CONTACTS = {
    "phone": "010-0000-0107",
    "guardians": [{"relation": "어머니", "name": "강보라", "phone": "010-0000-1107"}, {"relation": "아버지", "name": None, "phone": None}],
    "agencies": [{"kind": "wee_center", "name": "○○교육지원청 Wee센터", "contact": "담당 상담사", "phone": "02-000-0000", "referred_on": "2026-06-30", "note": "심층 상담 의뢰"}],
}


def raw(path, sql, *params):
    import sqlite3
    with sqlite3.connect(path) as con:
        return con.execute(sql, params).fetchall()


def test_contacts_round_trip_and_are_stored_encrypted(client, login_as, db, tmp_path):
    """학생 정보 고치기로 연락처 묶음을 저장하면 읽기 응답에 그대로 오고, DB 파일엔 암호문(enc:v1:)만 있다. 빈 목록 · ""로 비운다."""
    me = login_as(ME)
    sid = student_named(db, "강하루").id
    before = client.get(f"/api/students/{sid}", headers=me).json()
    assert (before["phone"], before["guardians"], before["agencies"]) == (None, [], [])

    saved = client.patch(f"/api/students/{sid}", json=CONTACTS, headers=me)

    assert saved.status_code == 200, saved.text
    body = client.get(f"/api/students/{sid}", headers=me).json()
    assert body["phone"] == "010-0000-0107" and body["guardians"] == CONTACTS["guardians"] and body["agencies"] == CONTACTS["agencies"]
    stored = raw(tmp_path / "test.db", "SELECT phone, guardians, agencies FROM students WHERE id = ?", sid)[0]
    assert all(value.startswith("enc:v1:") for value in stored) and not any("0107" in value or "Wee" in value for value in stored)
    # 보낸 칸만 바뀐다 — 이름만 고쳐도 연락처는 그대로
    client.patch(f"/api/students/{sid}", json={"name": "강하루"}, headers=me)
    assert client.get(f"/api/students/{sid}", headers=me).json()["guardians"] == CONTACTS["guardians"]
    cleared = client.patch(f"/api/students/{sid}", json={"phone": "", "guardians": [], "agencies": None}, headers=me).json()
    assert (cleared["phone"], cleared["guardians"], cleared["agencies"]) == (None, [], [])
    assert raw(tmp_path / "test.db", "SELECT phone, guardians, agencies FROM students WHERE id = ?", sid) == [(None, None, None)]


@pytest.mark.parametrize("body", [
    {"phone": "강하루 엄마"},                                                   # 글자가 섞인 연락처
    {"guardians": [{"relation": "", "phone": "010-0000-0000"}]},                # 관계 없음
    {"guardians": [{"relation": "어머니", "phone": "010-abcd"}]},               # 보호자 연락처에 글자
    {"guardians": [{"relation": "어머니"}] * 6},                                 # 보호자 6명
    {"agencies": [{"kind": "church", "name": "어딘가"}]},                        # 목록에 없는 종류
    {"agencies": [{"kind": "hospital", "name": ""}]},                           # 기관명 없음
    {"agencies": [{"kind": "hospital", "name": "병원", "referred_on": "어제"}]},  # 날짜가 아님
])
def test_contacts_reject_bad_values(client, login_as, db, body):
    me = login_as(ME)
    sid = student_named(db, "강하루").id

    assert client.patch(f"/api/students/{sid}", json=body, headers=me).status_code == 422


def test_contacts_of_someone_elses_student_are_404(client, login_as, db):
    sid = student_named(db, "문소율").id
    assert client.patch(f"/api/students/{sid}", json=CONTACTS, headers=login_as(ME)).status_code == 404


def test_csv_takes_only_the_seat_and_name_and_the_chosen_school_year(client, login_as, db):
    """일괄 등록은 학년도 · 학년 · 반 · 번호 · 이름뿐(결정 61) — 생년월일 · 연락처 · 보호자 열은 읽지 않고 넘어간다(학생 정보 창에서 적는다).
    학년도는 화면에서 고른 값(school_year)이 비운 줄에 적용되고, 줄에 적힌 학년도가 있으면 그 줄은 그 값. 범위 밖 학년도는 422."""
    me = login_as(ME)
    year = current_school_year() + 1
    text = ("학년도,학년,반,번호,이름,생년월일,연락처,보호자관계,보호자연락처\n"
            ",1,1,1,김새벽,2013-04-02,010-0000-0001,어머니,010-0000-1001\n"        # 학년도 비움 — 고른 학년도(다음 학년도)로
            f"{current_school_year()},1,1,3,박하늘,2013-05-06,엄마 번호,,\n")      # 올해로 적힌 줄 — 그대로 올해. 글자 연락처도 거절하지 않는다(읽지 않으니)

    preview = client.post("/api/students/csv", params={"dry_run": 1, "school_year": year}, files=csv_file(text), headers=me)

    assert preview.status_code == 200, preview.text
    assert preview.json() == {"school_years": [current_school_year(), year], "added": 2, "skipped": 0, "conflicts": [], **NO_LINKS}  # 두 학년도가 섞인 파일이라 둘 다 알리고, 졸업은 묻지 않는다
    done = client.post("/api/students/csv", params={"school_year": year}, files=csv_file(text), headers=me)
    assert done.status_code == 200, done.text
    new = student_named(db, "김새벽")
    assert (new.school_year, new.display_code, new.birth_date, new.phone, new.guardians) == (year, "1-1-01", None, None, None)
    assert (student_named(db, "박하늘").school_year, student_named(db, "박하늘").phone) == (current_school_year(), None)
    assert client.post("/api/students/csv", params={"school_year": 1999}, files=csv_file(text), headers=me).status_code == 422
