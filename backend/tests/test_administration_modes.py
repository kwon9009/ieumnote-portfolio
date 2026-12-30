from app.services.builtin_assessments import read_definitions, sync_builtin_assessments
from app.services.scoring import administration_modes, score


def test_modes_default_and_declared():
    assert administration_modes({}) == ["onscreen", "paper"]
    assert administration_modes({"administration": []}) == ["onscreen", "paper"]
    assert administration_modes({"administration": ["paper"]}) == ["paper"]
    assert administration_modes({"administration": ["paper", "onscreen", "weird"]}) == ["onscreen", "paper"]


def test_pc_ptsd5_scores_by_yes_count():
    definition = {d["id"]: d for d in read_definitions()}["pc_ptsd_5"]
    assert administration_modes(definition) == ["paper"]
    four = score(definition, [{"no": no, "value": 1 if no <= 4 else 0} for no in range(1, 6)])
    three = score(definition, [{"no": no, "value": 1 if no <= 3 else 0} for no in range(1, 6)])
    assert (four.total, four.band_label, four.crisis) == (4, "선별 양성", False)
    assert (three.total, three.band_label) == (3, "선별 음성")


def test_paper_only_assessment_cannot_start_on_screen(client, db, login_as):
    sync_builtin_assessments(db)
    db.commit()
    headers = login_as("test@school.kr")
    student_id = client.get("/api/students", headers=headers).json()[0]["id"]
    on_screen = client.post(
        "/api/runs", json={"student_id": student_id, "assessment_id": "pc_ptsd_5", "mode": "onscreen"}, headers=headers
    )
    assert on_screen.status_code == 422
    assert on_screen.json()["detail"] == "이 검사는 종이(면담)로만 실시합니다."
    paper = client.post(
        "/api/runs", json={"student_id": student_id, "assessment_id": "pc_ptsd_5", "mode": "paper"}, headers=headers
    )
    assert paper.status_code == 201, paper.text
    listed = {one["id"]: one for one in client.get("/api/assessments", headers=headers).json()}
    assert listed["pc_ptsd_5"]["modes"] == ["paper"]
    assert listed["phq_9"]["modes"] == ["onscreen", "paper"]
    assert listed["pc_ptsd_5"]["printable"] is True
    session = client.post(
        "/api/class-sessions", json={"assessment_id": "pc_ptsd_5", "grade": 2, "class_no": 1}, headers=headers
    )
    assert session.status_code == 422
    assert "종이(면담)" in session.json()["detail"]
    sheet = client.get("/api/assessments/pc_ptsd_5/sheet", headers=headers).json()
    assert len(sheet["items"]) == 5
    assert "자체 번역" in sheet["footer"]
