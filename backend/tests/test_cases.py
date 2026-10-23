from app.models import AuditLog, Counselor

def case_id_of(client, headers, code):
    """그 상담사의 학생 목록에서, 학생 코드로 가장 최근 케이스 번호를 찾는다."""
    rows = client.get("/api/students", headers=headers).json()
    return next(row["latest_case"]["id"] for row in rows if row["display_code"] == code)


def test_case_requires_login(client):
    """로그인하지 않고 케이스 상세를 요청하면 401 Unauthorized."""
    response = client.get("/api/cases/1")

    assert response.status_code == 401


def test_my_case_detail(client, login_as):
    """내 상담사 학생(중2-A-07)의 케이스 상세를 요청하면, 학생 코드와 상담일지 목록이 나온다."""
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "중2-A-07")

    response = client.get(f"/api/cases/{case_id}", headers=me)

    assert response.status_code == 200
    body = response.json()
    assert body["student"]["display_code"] == "중2-A-07"
    held = [note["held_at"] for note in body["notes"]]
    assert held == ["2026-08-12T14:00:00", "2026-06-30T14:00:00", "2026-05-12T14:00:00"]  # 최신순


def test_other_counselors_case_is_404(client, login_as):
    """다른 상담사 학생의 케이스를 요청하면 404 Not Found."""
    # 다른 상담사 학생(중1-A-02)의 케이스 번호를 알아낸 뒤, 내 토큰으로 그 번호를 직접 요청해 본다
    others_case_id = case_id_of(client, login_as("other@school.kr"), "중1-A-02")

    response = client.get(f"/api/cases/{others_case_id}", headers=login_as("test@school.kr"))

    assert response.status_code == 404  # 403이 아니라 404 — 그런 케이스가 있다는 것조차 알려 주지 않는다


def test_missing_and_others_case_look_the_same(client, login_as):
    """없는 케이스와 남의 케이스를 요청하면, 똑같이 404 Not Found가 나온다."""
    others_case_id = case_id_of(client, login_as("other@school.kr"), "중1-A-02")
    my_headers = login_as("test@school.kr")

    others = client.get(f"/api/cases/{others_case_id}", headers=my_headers)
    missing = client.get("/api/cases/9999", headers=my_headers)

    assert missing.status_code == 404
    assert others.json() == missing.json()  # 남의 케이스와 없는 케이스의 답이 글자까지 같다

def test_opening_my_case_leaves_one_audit_row(client, login_as, db):
    """내 케이스르를 열면 열람 기록이 한 줄 남는다 - 누가, 무엇을, 어느 케이스에, 언제"""
    me = login_as("test@school.kr")
    case_id = case_id_of(client, me, "중2-A-07")

    client.get(f"/api/cases/{case_id}", headers=me)
    
    # 감사 로그 확인
    logs = db.query(AuditLog).filter(AuditLog.action == "view_case").all()  # 학생 목록(list_students) 기록은 따로
    my_id = db.query(Counselor).filter_by(email="test@school.kr").one().id
    assert len(logs) == 1
    assert (logs[0].counselor_id, logs[0].action, logs[0].target_type, logs[0].target_id) == (my_id, "view_case", "case", case_id)
    assert logs[0].created_at is not None  # 언제 열었는지 기록이 남는다

def test_denied_case_leaves_no_audit_row(client, login_as, db):
    """남의 케이스는 404로 열리지 않았으니 열람 기록도 남지 않는다."""
    others_case_id = case_id_of(client, login_as("other@school.kr"), "중1-A-02")

    client.get(f"/api/cases/{others_case_id}", headers=login_as("test@school.kr"))

    assert db.query(AuditLog).filter(AuditLog.action == "view_case").count() == 0  # 케이스 열람 기록이 남지 않는다
