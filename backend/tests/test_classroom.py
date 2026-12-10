"""학급 실시 (F7, 결정 73): 세션 열기 · 세션 코드로 번호 고르기 · 실시 생성과 담당 · 진행 현황 · 중복 · 다른 계정의 학생(명단에 없다, F25-j) · 닫기 · 위기 알림이 세션 상담사에게."""
import pytest

from app.core.clock import current_school_year
from app.models import AssessmentRun, AuditLog, ClassSession, ClassSessionStudent, Counselor, RiskAlert, RunCode, Student
from app.services.builtin_assessments import sync_builtin_assessments

ME = "test@school.kr"
OTHER = "other@school.kr"


@pytest.fixture(autouse=True)
def builtin_assessments(db):
    sync_builtin_assessments(db)
    db.commit()


@pytest.fixture
def class_2_1(db):
    """2학년 1반: 강하루(내 학생, 7번) + 담당 없는 둘(8 · 9번) + 다른 계정의 학생(10번). 10번은 내 명단에도 번호 목록에도 없어야 한다 (F25-j)."""
    other = db.query(Student).filter(Student.name == "문소율").one().counselor_id
    for number, name, counselor_id in ((8, "새학생팔", None), (9, "새학생구", None), (10, "남의학생", other)):
        db.add(Student(name=name, school_year=current_school_year(), grade=2, class_no=1, number=number, counselor_id=counselor_id))
    db.commit()


def open_session(client, headers, assessment_id="gad_7", grade=2, class_no=1):
    response = client.post("/api/class-sessions", json={"assessment_id": assessment_id, "grade": grade, "class_no": class_no}, headers=headers)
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
    assert body["label"] == "2학년 1반" and body["assessment_name"] == "GAD-7" and len(body["code"]) == 6 and body["closed_at"] is None
    assert [(row["number"], row["name"], row["status"]) for row in body["rows"]] == [(7, "강하루", "none"), (8, "새학생팔", "none"), (9, "새학생구", "none")]
    assert "남의학생" not in str(body)  # 다른 계정의 학생은 명단에 없다 (F25-j, 결정 150)
    assert (body["joined"], body["done"], body["item_count"]) == (0, 0, 7)
    assert client.get(f"/api/class-sessions/{body['id']}", headers=me).json()["code"] == body["code"]
    assert [one["label"] for one in client.get("/api/class-sessions", headers=me).json()] == ["2학년 1반"]
    other = login_as(OTHER)
    assert client.get(f"/api/class-sessions/{body['id']}", headers=other).status_code == 404  # 남의 세션
    assert client.get("/api/class-sessions", headers=other).json() == []
    empty = client.post("/api/class-sessions", json={"assessment_id": "gad_7", "grade": 6, "class_no": 9}, headers=me)
    assert empty.status_code == 409 and "명단이 없습니다" in empty.json()["detail"]
    assert client.post("/api/class-sessions", json={"assessment_id": "nope", "grade": 2, "class_no": 1}, headers=me).status_code == 404
    assert [row.action for row in db.query(AuditLog).filter(AuditLog.target_type == "session").all()] == ["create_session"]


def test_go_with_a_session_code_shows_numbers_without_names(client, login_as, class_2_1):
    me = login_as(ME)
    code = open_session(client, me)["code"]
    response = client.post("/api/go", json={"code": f"{code[:3]} {code[3:]}"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["kind"] == "class" and body["access_token"] is None and body["class_label"] == "2학년 1반" and body["assessment_name"] == "GAD-7"
    assert body["numbers"] == [{"number": 7, "status": "none"}, {"number": 8, "status": "none"}, {"number": 9, "status": "none"}]  # 다른 계정의 학생(10번)은 번호 목록에 없다
    assert "강하루" not in str(body) and all(set(one) == {"number", "status"} for one in body["numbers"])  # 이름은 가지 않는다


def test_join_creates_the_run_claims_the_student_and_the_token_only_takes(client, login_as, db, class_2_1):
    me = login_as(ME)
    session = open_session(client, me)
    take = take_headers(client, session["code"], 8)  # 담당 없는 학생
    run = db.query(AssessmentRun).filter(AssessmentRun.session_id == session["id"]).one()
    assert (run.mode, run.student.number, run.student.counselor_id is not None) == ("class", 8, True)  # 담당이 됐다
    assert db.query(RunCode).filter(RunCode.run_id == run.id).one().code == ""  # /go 로 열리는 코드가 아니다
    assert client.get("/api/take/form", headers=take).json()["run_id"] == run.id
    assert client.get("/api/students", headers=take).status_code == 401
    rows = {row["number"]: row for row in client.get(f"/api/class-sessions/{session['id']}", headers=me).json()["rows"]}
    assert rows[8]["status"] == "joined" and rows[8]["run_id"] == run.id
    assert client.post("/api/go", json={"code": session["code"]}).json()["numbers"][1] == {"number": 8, "status": "joined"}
    again = take_headers(client, session["code"], 8)  # 같은 번호를 다시(새로고침) — 옛 탭은 끊긴다
    assert client.get("/api/take/form", headers=take).status_code == 401 and client.get("/api/take/form", headers=again).status_code == 200
    assert db.query(AssessmentRun).filter(AssessmentRun.session_id == session["id"]).count() == 1  # 실시는 하나 그대로
    assert [row.action for row in db.query(AuditLog).filter(AuditLog.action == "join_session").all()] == ["join_session", "join_session"]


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
    assert done_again.status_code == 409 and done_again.json()["detail"].startswith("이미 제출한 번호예요")
    assert client.post("/api/go", json={"code": session["code"]}).json()["numbers"][0] == {"number": 7, "status": "done"}
    assert client.get(f"/api/runs/{rows[7]['run_id']}", headers=me).json()["mode"] == "class"
    brief = client.get("/api/class-sessions", headers=me).json()[0]
    assert (brief["done"], brief["total"]) == (1, 3)  # 다른 계정의 학생(10번)은 세지 않는다


def test_wrong_numbers_other_counselors_students_and_closed_sessions(client, login_as, db, class_2_1):
    me = login_as(ME)
    session = open_session(client, me)
    missing = join(client, session["code"], 55)
    assert missing.status_code == 404 and missing.json()["detail"].startswith("그 번호의 학생이 명단에 없어요")
    other = join(client, session["code"], 10)  # 다른 계정의 학생: 명단에 없는 번호와 똑같이 답한다 (F25-j)
    assert (other.status_code, other.json()["detail"]) == (missing.status_code, missing.json()["detail"])
    assert db.query(Student).filter(Student.name == "남의학생").one().counselor_id != session_counselor(db, session["id"])  # 담당도 바뀌지 않았다
    assert join(client, "000000", 7).status_code == 404
    assert join(client, session["code"], 0).status_code == 422
    nine = take_headers(client, session["code"], 9)
    closed = client.post(f"/api/class-sessions/{session['id']}/close", headers=me)
    assert closed.status_code == 200 and closed.json()["closed_at"] is not None
    assert join(client, session["code"], 8).status_code == 404  # 닫힌 뒤 새 참여는 안 된다
    assert client.post("/api/go", json={"code": session["code"]}).status_code == 404
    cut = client.get("/api/take/form", headers=nine)  # 답하던 학생의 화면도 끝난다 (F23-l, 결정 134. 전에는 제출까지 됐다)
    assert cut.status_code == 401 and cut.json()["detail"].startswith("검사 시간이 끝났어요")
    assert client.get("/api/class-sessions", headers=me).json() == []
    assert client.post(f"/api/class-sessions/{session['id']}/close", headers=me).status_code == 200  # 또 닫아도 그대로
    actions = [row.action for row in db.query(AuditLog).filter(AuditLog.target_type == "session").order_by(AuditLog.id).all()]
    assert actions == ["create_session", "close_session"]


def test_closing_the_session_ends_the_screens_of_students_still_answering(client, login_as, db, class_2_1):
    """'세션 닫기'는 답하던 학생의 화면까지 끝낸다 (F23-l, 결정 134): 그 학생 기기의 요청은 모두 401이고, 저장한 답은 남는다.
    마친 학생의 결과는 그대로이고, 마치지 못한 실시는 상담사가 화면 실시의 주소로 이어서 마친다."""
    me = login_as(ME)
    session = open_session(client, me)
    haru = take_headers(client, session["code"], 7)  # 끝까지 하고 제출하는 학생
    nine = take_headers(client, session["code"], 9)  # 세 문항까지 답한 학생
    for no in range(1, 8):
        assert client.put(f"/api/take/answers/{no}", json={"value": 1}, headers=haru).status_code == 204
    assert client.post("/api/take/submit", headers=haru).status_code == 204
    for no in range(1, 4):
        assert client.put(f"/api/take/answers/{no}", json={"value": 2}, headers=nine).status_code == 204
    assert client.get("/api/take/status", headers=nine).json() == {"finished": False}  # 닫기 전에는 통한다
    assert client.post(f"/api/class-sessions/{session['id']}/close", headers=me).status_code == 200
    for method, path, body in (("GET", "/api/take/status", None), ("GET", "/api/take/form", None), ("PUT", "/api/take/answers/4", {"value": 2}), ("POST", "/api/take/submit", None)):
        refused = client.request(method, path, json=body, headers=nine)
        assert refused.status_code == 401 and refused.json()["detail"] == "검사 시간이 끝났어요. 지금까지 답한 것은 저장되어 있어요. 다 못 했으면 선생님께 말해 주세요.", (path, refused.text)
    rows = {row["number"]: row for row in client.get(f"/api/class-sessions/{session['id']}", headers=me).json()["rows"]}
    assert (rows[7]["status"], rows[7]["total_score"]) == ("done", 7)  # 마친 학생의 결과는 그대로
    assert (rows[9]["status"], rows[9]["seen_count"]) == ("joined", 3)  # 거절된 4번 답은 저장되지 않았고, 앞의 셋은 남았다
    run_id = rows[9]["run_id"]
    form = client.get(f"/api/runs/{run_id}/form", headers=me)  # 상담사가 자기 화면에서 이어서 연다
    assert form.status_code == 200 and [saved["no"] for saved in form.json()["answers"]] == [1, 2, 3]
    for no in range(4, 8):
        assert client.put(f"/api/runs/{run_id}/answers/{no}", json={"value": 0}, headers=me).status_code == 204
    assert client.post(f"/api/runs/{run_id}/submit", headers=me).status_code == 204
    rows = {row["number"]: row for row in client.get(f"/api/class-sessions/{session['id']}", headers=me).json()["rows"]}
    assert (rows[9]["status"], rows[9]["total_score"]) == ("done", 6)
    assert client.get(f"/api/runs/{run_id}", headers=me).json()["mode"] == "class"  # 방식은 학급 실시 그대로 남는다


def test_closing_a_session_leaves_other_runs_alone(client, login_as, db, class_2_1):
    """세션을 닫아도 다른 세션의 학생과, 코드로 연 '다른 기기에서 실시'는 그대로 이어진다 (F23-l)."""
    me = login_as(ME)
    first = open_session(client, me)
    eight = take_headers(client, first["code"], 8)
    second = open_session(client, me, grade=2, class_no=1)  # 같은 반에 연 다른 세션
    nine = take_headers(client, second["code"], 9)
    haru = db.query(Student).filter(Student.name == "강하루").one()
    run = client.post("/api/runs", json={"student_id": haru.id, "assessment_id": "gad_7", "mode": "onscreen"}, headers=me).json()
    code = client.post(f"/api/runs/{run['id']}/code", headers=me).json()["code"]
    device = {"Authorization": f"Bearer {client.post('/api/go', json={'code': code}).json()['access_token']}"}
    assert client.post(f"/api/class-sessions/{first['id']}/close", headers=me).status_code == 200
    assert client.get("/api/take/status", headers=eight).status_code == 401  # 닫은 세션의 학생
    assert client.get("/api/take/status", headers=nine).json() == {"finished": False}  # 열려 있는 세션의 학생
    assert client.get("/api/take/status", headers=device).json() == {"finished": False}  # 세션과 상관없는 실시
    assert client.put("/api/take/answers/1", json={"value": 1}, headers=nine).status_code == 204
    assert client.put("/api/take/answers/1", json={"value": 1}, headers=device).status_code == 204


def test_crisis_answer_in_class_alerts_the_session_counselor(client, login_as, db, class_2_1):
    me = login_as(ME)
    session = open_session(client, me, assessment_id="phq_a")
    nine = take_headers(client, session["code"], 9)  # 담당 없던 학생 — 참여하며 내 학생이 됐다
    assert client.put("/api/take/answers/9", json={"value": 2}, headers=nine).status_code == 204
    student = db.query(Student).filter(Student.name == "새학생구").one()
    alert = db.query(RiskAlert).filter(RiskAlert.student_id == student.id).one()
    assert alert.source == "assessment_item" and student.counselor_id == db.query(Counselor).filter(Counselor.email == ME).one().id  # 담당이 된 상담사에게
    assert client.get("/api/alerts/pending", headers=me).json()["unacked"] >= 1  # 그 상담사의 미확인 알림에 보인다
    assert client.get("/api/alerts/pending", headers=login_as(OTHER)).json()["unacked"] == 0


def test_session_codes_never_collide_with_run_codes(client, login_as, db, class_2_1):
    me = login_as(ME)
    session = open_session(client, me)
    run = client.post("/api/runs", json={"student_id": db.query(Student).filter(Student.name == "강하루").one().id, "assessment_id": "gad_7", "mode": "onscreen"}, headers=me).json()
    code = client.post(f"/api/runs/{run['id']}/code", headers=me).json()["code"]
    assert code != session["code"]
    assert client.post("/api/go", json={"code": code}).json()["kind"] == "run"
    assert client.post("/api/go", json={"code": session["code"]}).json()["kind"] == "class"
    assert db.query(ClassSession).count() == 1


def class_ids(db):
    """2학년 1반 학생의 번호(id): 출석번호로 찾는다."""
    return {student.number: student.id for student in db.query(Student).filter(Student.school_year == current_school_year(), Student.grade == 2, Student.class_no == 1).all()}


def test_open_session_for_some_students_of_the_class(client, login_as, db, class_2_1):
    """일부만 고른 세션 (F25-i, 결정 149): 고른 학생만 진행 현황과 학생 기기의 번호 목록에 있고, 고르지 않은 번호로는 참여하지 못한다."""
    me = login_as(ME)
    ids = class_ids(db)
    response = client.post("/api/class-sessions", json={"assessment_id": "gad_7", "grade": 2, "class_no": 1, "student_ids": [ids[9], ids[7]]}, headers=me)
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["label"] == "2학년 1반 2명"
    assert [(row["number"], row["name"], row["status"]) for row in body["rows"]] == [(7, "강하루", "none"), (9, "새학생구", "none")]  # 반 명단의 순서 그대로
    assert {(row.session_id, row.student_id) for row in db.query(ClassSessionStudent).all()} == {(body["id"], ids[7]), (body["id"], ids[9])}
    brief = client.get("/api/class-sessions", headers=me).json()
    assert [(one["label"], one["total"]) for one in brief] == [("2학년 1반 2명", 2)]
    go = client.post("/api/go", json={"code": body["code"]}).json()
    assert go["class_label"] == "2학년 1반" and go["numbers"] == [{"number": 7, "status": "none"}, {"number": 9, "status": "none"}]  # 학생 기기에는 반 이름과 고른 번호만
    outside = join(client, body["code"], 8)  # 고르지 않은 번호: 화면의 목록에 없고, 주소를 직접 불러도 막힌다
    assert outside.status_code == 404 and "대상이 아닌 번호" in outside.json()["detail"]
    assert db.query(AssessmentRun).filter(AssessmentRun.session_id == body["id"]).count() == 0
    assert db.query(Student).filter(Student.name == "새학생팔").one().counselor_id is None  # 참여하지 못했으니 담당도 그대로
    assert join(client, body["code"], 9).status_code == 200
    assert [(row["number"], row["status"]) for row in client.get(f"/api/class-sessions/{body['id']}", headers=me).json()["rows"]] == [(7, "none"), (9, "joined")]


def test_picking_the_whole_class_or_nobody_or_outsiders(client, login_as, db, class_2_1):
    """반 전원을 고르면 반 전체로 연다(고른 학생의 줄을 만들지 않는다). 한 명도 고르지 않았거나 그 반이 아닌 학생이 섞이면 422이고 세션은 생기지 않는다."""
    me = login_as(ME)
    ids = class_ids(db)
    mine = [ids[7], ids[8], ids[9]]  # 내게 보이는 반 전원. 10번은 다른 계정의 학생이라 내 명단에 없다 (F25-j)
    whole = client.post("/api/class-sessions", json={"assessment_id": "gad_7", "grade": 2, "class_no": 1, "student_ids": mine}, headers=me)
    assert whole.status_code == 201, whole.text
    assert whole.json()["label"] == "2학년 1반" and len(whole.json()["rows"]) == len(mine) == len(ids) - 1
    assert db.query(ClassSessionStudent).count() == 0
    nobody = client.post("/api/class-sessions", json={"assessment_id": "gad_7", "grade": 2, "class_no": 1, "student_ids": []}, headers=me)
    assert nobody.status_code == 422 and "한 명 이상" in nobody.json()["detail"]
    outsider = db.query(Student).filter((Student.grade != 2) | (Student.class_no != 1)).first()
    assert outsider is not None
    mixed = client.post("/api/class-sessions", json={"assessment_id": "gad_7", "grade": 2, "class_no": 1, "student_ids": [ids[7], outsider.id]}, headers=me)
    assert mixed.status_code == 422 and "학생이 아닌 학생" in mixed.json()["detail"]
    hidden = client.post("/api/class-sessions", json={"assessment_id": "gad_7", "grade": 2, "class_no": 1, "student_ids": [ids[7], ids[10]]}, headers=me)
    assert (hidden.status_code, hidden.json()["detail"]) == (mixed.status_code, mixed.json()["detail"])  # 다른 계정의 학생을 섞어도 그 반이 아닌 학생과 똑같이 답한다
    assert db.query(ClassSession).count() == 1 and db.query(ClassSessionStudent).count() == 0  # 열린 것은 반 전체 하나뿐
