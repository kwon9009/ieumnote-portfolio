import pytest

from app.core.clock import current_school_year
from app.models import (
    AssessmentRun,
    AuditLog,
    ClassSession,
    ClassSessionStudent,
    Counselor,
    RiskAlert,
    RunCode,
    Student,
)
from app.services.builtin_assessments import sync_builtin_assessments

ME = "test@school.kr"
OTHER = "other@school.kr"


@pytest.fixture(autouse=True)
def builtin_assessments(db):
    sync_builtin_assessments(db)
    db.commit()


@pytest.fixture
def class_2_1(db):
    """2학년 1반: 내 학생(7번), 담당 없는 학생 둘(8, 9번), 다른 상담사의 학생(10번)."""
    other = db.query(Student).filter(Student.name == "문소율").one().counselor_id
    for number, name, counselor_id in ((8, "새학생팔", None), (9, "새학생구", None), (10, "남의학생", other)):
        db.add(
            Student(
                name=name,
                school_year=current_school_year(),
                grade=2,
                class_no=1,
                number=number,
                counselor_id=counselor_id,
            )
        )
    db.commit()


def open_session(client, headers, assessment_id="gad_7", grade=2, class_no=1):
    response = client.post(
        "/api/class-sessions",
        json={"assessment_id": assessment_id, "grade": grade, "class_no": class_no},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def session_counselor(db, session_id):
    return db.get(ClassSession, session_id).counselor_id


def join(client, code, number):
    return client.post(f"/api/class/{code}/join", json={"number": number})


def take_headers(client, code, number):
    response = join(client, code, number)
    assert response.status_code == 200, response.text
    assert response.json()["kind"] == "run"
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_open_session_lists_the_class_by_number(client, login_as, db, class_2_1):
    me = login_as(ME)
    body = open_session(client, me)
    assert body["label"] == "2학년 1반"
    assert body["assessment_name"] == "GAD-7"
    assert len(body["code"]) == 6
    assert body["closed_at"] is None
    assert [(row["number"], row["name"], row["status"]) for row in body["rows"]] == [
        (7, "강하루", "none"),
        (8, "새학생팔", "none"),
        (9, "새학생구", "none"),
    ]
    assert "남의학생" not in str(body)
    assert (body["joined"], body["done"], body["item_count"]) == (0, 0, 7)
    assert client.get(f"/api/class-sessions/{body['id']}", headers=me).json()["code"] == body["code"]
    assert [one["label"] for one in client.get("/api/class-sessions", headers=me).json()] == ["2학년 1반"]
    other = login_as(OTHER)
    assert client.get(f"/api/class-sessions/{body['id']}", headers=other).status_code == 404
    assert client.get("/api/class-sessions", headers=other).json() == []
    empty = client.post("/api/class-sessions", json={"assessment_id": "gad_7", "grade": 6, "class_no": 9}, headers=me)
    assert empty.status_code == 409
    assert "명단이 없습니다" in empty.json()["detail"]
    assert (
        client.post(
            "/api/class-sessions", json={"assessment_id": "nope", "grade": 2, "class_no": 1}, headers=me
        ).status_code
        == 404
    )
    assert [row.action for row in db.query(AuditLog).filter(AuditLog.target_type == "session").all()] == [
        "create_session"
    ]


def test_go_with_a_session_code_shows_numbers_without_names(client, login_as, class_2_1):
    me = login_as(ME)
    code = open_session(client, me)["code"]
    response = client.post("/api/go", json={"code": f"{code[:3]} {code[3:]}"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["kind"] == "class"
    assert body["access_token"] is None
    assert body["class_label"] == "2학년 1반"
    assert body["assessment_name"] == "GAD-7"
    assert body["numbers"] == [
        {"number": 7, "status": "none"},
        {"number": 8, "status": "none"},
        {"number": 9, "status": "none"},
    ]
    assert "강하루" not in str(body)
    assert all(set(one) == {"number", "status"} for one in body["numbers"])


def test_join_creates_the_run_claims_the_student_and_the_token_only_takes(client, login_as, db, class_2_1):
    me = login_as(ME)
    session = open_session(client, me)
    take = take_headers(client, session["code"], 8)
    run = db.query(AssessmentRun).filter(AssessmentRun.session_id == session["id"]).one()
    assert (run.mode, run.student.number, run.student.counselor_id is not None) == ("class", 8, True)
    assert db.query(RunCode).filter(RunCode.run_id == run.id).one().code == ""
    assert client.get("/api/take/form", headers=take).json()["run_id"] == run.id
    assert client.get("/api/students", headers=take).status_code == 401
    rows = {row["number"]: row for row in client.get(f"/api/class-sessions/{session['id']}", headers=me).json()["rows"]}
    assert rows[8]["status"] == "joined"
    assert rows[8]["run_id"] == run.id
    assert client.post("/api/go", json={"code": session["code"]}).json()["numbers"][1] == {
        "number": 8,
        "status": "joined",
    }
    again = take_headers(client, session["code"], 8)
    assert client.get("/api/take/form", headers=take).status_code == 401
    assert client.get("/api/take/form", headers=again).status_code == 200
    assert db.query(AssessmentRun).filter(AssessmentRun.session_id == session["id"]).count() == 1
    assert [row.action for row in db.query(AuditLog).filter(AuditLog.action == "join_session").all()] == [
        "join_session",
        "join_session",
    ]


def test_answers_submit_and_the_counselor_sees_progress_and_scores(client, login_as, db, class_2_1):
    me = login_as(ME)
    session = open_session(client, me)
    haru = take_headers(client, session["code"], 7)
    nine = take_headers(client, session["code"], 9)
    for no in range(1, 8):
        assert client.put(f"/api/take/answers/{no}", json={"value": 2}, headers=haru).status_code == 204
    for no in range(1, 4):
        client.put(f"/api/take/answers/{no}", json={"value": 0}, headers=nine)
    status = client.get(f"/api/class-sessions/{session['id']}", headers=me).json()
    rows = {row["number"]: row for row in status["rows"]}
    assert (rows[7]["status"], rows[7]["seen_count"], rows[7]["total_score"]) == ("joined", 7, None)
    assert (rows[9]["status"], rows[9]["seen_count"]) == ("joined", 3)
    assert (status["joined"], status["done"]) == (2, 0)
    assert client.post("/api/take/submit", headers=haru).status_code == 204
    status = client.get(f"/api/class-sessions/{session['id']}", headers=me).json()
    rows = {row["number"]: row for row in status["rows"]}
    assert (rows[7]["status"], rows[7]["total_score"], rows[7]["band_label"]) == ("done", 14, "중간 수준")
    assert (status["joined"], status["done"]) == (2, 1)
    done_again = join(client, session["code"], 7)
    assert done_again.status_code == 409
    assert done_again.json()["detail"].startswith("이미 제출한 번호예요")
    assert client.post("/api/go", json={"code": session["code"]}).json()["numbers"][0] == {
        "number": 7,
        "status": "done",
    }
    assert client.get(f"/api/runs/{rows[7]['run_id']}", headers=me).json()["mode"] == "class"
    brief = client.get("/api/class-sessions", headers=me).json()[0]
    assert (brief["done"], brief["total"]) == (1, 3)


def test_wrong_numbers_other_counselors_students_and_closed_sessions(client, login_as, db, class_2_1):
    me = login_as(ME)
    session = open_session(client, me)
    missing = join(client, session["code"], 55)
    assert missing.status_code == 404
    assert missing.json()["detail"].startswith("그 번호의 학생이 명단에 없어요")
    other = join(client, session["code"], 10)
    assert (other.status_code, other.json()["detail"]) == (missing.status_code, missing.json()["detail"])
    assert db.query(Student).filter(Student.name == "남의학생").one().counselor_id != session_counselor(
        db, session["id"]
    )
    assert join(client, "000000", 7).status_code == 404
    assert join(client, session["code"], 0).status_code == 422
    nine = take_headers(client, session["code"], 9)
    closed = client.post(f"/api/class-sessions/{session['id']}/close", headers=me)
    assert closed.status_code == 200
    assert closed.json()["closed_at"] is not None
    assert join(client, session["code"], 8).status_code == 404
    assert client.post("/api/go", json={"code": session["code"]}).status_code == 404
    cut = client.get("/api/take/form", headers=nine)
    assert cut.status_code == 401
    assert cut.json()["detail"].startswith("검사 시간이 끝났어요")
    assert client.get("/api/class-sessions", headers=me).json() == []
    assert client.post(f"/api/class-sessions/{session['id']}/close", headers=me).status_code == 200
    actions = [
        row.action for row in db.query(AuditLog).filter(AuditLog.target_type == "session").order_by(AuditLog.id).all()
    ]
    assert actions == ["create_session", "close_session"]


def test_closing_the_session_ends_the_screens_of_students_still_answering(client, login_as, db, class_2_1):
    me = login_as(ME)
    session = open_session(client, me)
    haru = take_headers(client, session["code"], 7)
    nine = take_headers(client, session["code"], 9)
    for no in range(1, 8):
        assert client.put(f"/api/take/answers/{no}", json={"value": 1}, headers=haru).status_code == 204
    assert client.post("/api/take/submit", headers=haru).status_code == 204
    for no in range(1, 4):
        assert client.put(f"/api/take/answers/{no}", json={"value": 2}, headers=nine).status_code == 204
    assert client.get("/api/take/status", headers=nine).json() == {"finished": False}
    assert client.post(f"/api/class-sessions/{session['id']}/close", headers=me).status_code == 200
    for method, path, body in (
        ("GET", "/api/take/status", None),
        ("GET", "/api/take/form", None),
        ("PUT", "/api/take/answers/4", {"value": 2}),
        ("POST", "/api/take/submit", None),
    ):
        refused = client.request(method, path, json=body, headers=nine)
        assert (
            refused.status_code == 401
            and refused.json()["detail"]
            == "검사 시간이 끝났어요. 지금까지 답한 것은 저장되어 있어요. 다 못 했으면 선생님께 말해 주세요."
        ), (path, refused.text)
    rows = {row["number"]: row for row in client.get(f"/api/class-sessions/{session['id']}", headers=me).json()["rows"]}
    assert (rows[7]["status"], rows[7]["total_score"]) == ("done", 7)
    assert (rows[9]["status"], rows[9]["seen_count"]) == ("joined", 3)
    run_id = rows[9]["run_id"]
    form = client.get(f"/api/runs/{run_id}/form", headers=me)
    assert form.status_code == 200
    assert [saved["no"] for saved in form.json()["answers"]] == [1, 2, 3]
    for no in range(4, 8):
        assert client.put(f"/api/runs/{run_id}/answers/{no}", json={"value": 0}, headers=me).status_code == 204
    assert client.post(f"/api/runs/{run_id}/submit", headers=me).status_code == 204
    rows = {row["number"]: row for row in client.get(f"/api/class-sessions/{session['id']}", headers=me).json()["rows"]}
    assert (rows[9]["status"], rows[9]["total_score"]) == ("done", 6)
    assert client.get(f"/api/runs/{run_id}", headers=me).json()["mode"] == "class"


def test_closing_a_session_leaves_other_runs_alone(client, login_as, db, class_2_1):
    me = login_as(ME)
    first = open_session(client, me)
    eight = take_headers(client, first["code"], 8)
    second = open_session(client, me, grade=2, class_no=1)
    nine = take_headers(client, second["code"], 9)
    haru = db.query(Student).filter(Student.name == "강하루").one()
    run = client.post(
        "/api/runs", json={"student_id": haru.id, "assessment_id": "gad_7", "mode": "onscreen"}, headers=me
    ).json()
    code = client.post(f"/api/runs/{run['id']}/code", headers=me).json()["code"]
    device = {"Authorization": f"Bearer {client.post('/api/go', json={'code': code}).json()['access_token']}"}
    assert client.post(f"/api/class-sessions/{first['id']}/close", headers=me).status_code == 200
    assert client.get("/api/take/status", headers=eight).status_code == 401
    assert client.get("/api/take/status", headers=nine).json() == {"finished": False}
    assert client.get("/api/take/status", headers=device).json() == {"finished": False}
    assert client.put("/api/take/answers/1", json={"value": 1}, headers=nine).status_code == 204
    assert client.put("/api/take/answers/1", json={"value": 1}, headers=device).status_code == 204


def test_crisis_answer_in_class_alerts_the_session_counselor(client, login_as, db, class_2_1):
    me = login_as(ME)
    session = open_session(client, me, assessment_id="phq_a")
    nine = take_headers(client, session["code"], 9)
    assert client.put("/api/take/answers/9", json={"value": 2}, headers=nine).status_code == 204
    student = db.query(Student).filter(Student.name == "새학생구").one()
    alert = db.query(RiskAlert).filter(RiskAlert.student_id == student.id).one()
    assert alert.source == "assessment_item"
    assert student.counselor_id == db.query(Counselor).filter(Counselor.email == ME).one().id
    assert client.get("/api/alerts/pending", headers=me).json()["unacked"] >= 1
    assert client.get("/api/alerts/pending", headers=login_as(OTHER)).json()["unacked"] == 0


def test_session_codes_never_collide_with_run_codes(client, login_as, db, class_2_1):
    me = login_as(ME)
    session = open_session(client, me)
    run = client.post(
        "/api/runs",
        json={
            "student_id": db.query(Student).filter(Student.name == "강하루").one().id,
            "assessment_id": "gad_7",
            "mode": "onscreen",
        },
        headers=me,
    ).json()
    code = client.post(f"/api/runs/{run['id']}/code", headers=me).json()["code"]
    assert code != session["code"]
    assert client.post("/api/go", json={"code": code}).json()["kind"] == "run"
    assert client.post("/api/go", json={"code": session["code"]}).json()["kind"] == "class"
    assert db.query(ClassSession).count() == 1


def class_ids(db):
    """출석번호로 학생 id를 찾는다."""
    return {
        student.number: student.id
        for student in db.query(Student)
        .filter(Student.school_year == current_school_year(), Student.grade == 2, Student.class_no == 1)
        .all()
    }


def test_open_session_for_some_students_of_the_class(client, login_as, db, class_2_1):
    me = login_as(ME)
    ids = class_ids(db)
    response = client.post(
        "/api/class-sessions",
        json={"assessment_id": "gad_7", "grade": 2, "class_no": 1, "student_ids": [ids[9], ids[7]]},
        headers=me,
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["label"] == "2학년 1반 2명"
    assert [(row["number"], row["name"], row["status"]) for row in body["rows"]] == [
        (7, "강하루", "none"),
        (9, "새학생구", "none"),
    ]
    assert {(row.session_id, row.student_id) for row in db.query(ClassSessionStudent).all()} == {
        (body["id"], ids[7]),
        (body["id"], ids[9]),
    }
    brief = client.get("/api/class-sessions", headers=me).json()
    assert [(one["label"], one["total"]) for one in brief] == [("2학년 1반 2명", 2)]
    go = client.post("/api/go", json={"code": body["code"]}).json()
    assert go["class_label"] == "2학년 1반"
    assert go["numbers"] == [
        {"number": 7, "status": "none"},
        {"number": 9, "status": "none"},
    ]
    outside = join(client, body["code"], 8)
    assert outside.status_code == 404
    assert "대상이 아닌 번호" in outside.json()["detail"]
    assert db.query(AssessmentRun).filter(AssessmentRun.session_id == body["id"]).count() == 0
    assert db.query(Student).filter(Student.name == "새학생팔").one().counselor_id is None
    assert join(client, body["code"], 9).status_code == 200
    assert [
        (row["number"], row["status"])
        for row in client.get(f"/api/class-sessions/{body['id']}", headers=me).json()["rows"]
    ] == [(7, "none"), (9, "joined")]


def test_picking_the_whole_class_or_nobody_or_outsiders(client, login_as, db, class_2_1):
    me = login_as(ME)
    ids = class_ids(db)
    mine = [ids[7], ids[8], ids[9]]
    whole = client.post(
        "/api/class-sessions",
        json={"assessment_id": "gad_7", "grade": 2, "class_no": 1, "student_ids": mine},
        headers=me,
    )
    assert whole.status_code == 201, whole.text
    assert whole.json()["label"] == "2학년 1반"
    assert len(whole.json()["rows"]) == len(mine) == len(ids) - 1
    assert db.query(ClassSessionStudent).count() == 0
    nobody = client.post(
        "/api/class-sessions", json={"assessment_id": "gad_7", "grade": 2, "class_no": 1, "student_ids": []}, headers=me
    )
    assert nobody.status_code == 422
    assert "한 명 이상" in nobody.json()["detail"]
    outsider = db.query(Student).filter((Student.grade != 2) | (Student.class_no != 1)).first()
    assert outsider is not None
    mixed = client.post(
        "/api/class-sessions",
        json={"assessment_id": "gad_7", "grade": 2, "class_no": 1, "student_ids": [ids[7], outsider.id]},
        headers=me,
    )
    assert mixed.status_code == 422
    assert "학생이 아닌 학생" in mixed.json()["detail"]
    hidden = client.post(
        "/api/class-sessions",
        json={"assessment_id": "gad_7", "grade": 2, "class_no": 1, "student_ids": [ids[7], ids[10]]},
        headers=me,
    )
    assert (hidden.status_code, hidden.json()["detail"]) == (mixed.status_code, mixed.json()["detail"])
    assert db.query(ClassSession).count() == 1
    assert db.query(ClassSessionStudent).count() == 0
