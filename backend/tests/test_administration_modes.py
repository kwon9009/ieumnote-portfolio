"""허용 실시 방식 (F18-c, 결정 89): 정의의 administration — 종이(면담)만인 검사는 화면 · 다른 기기 · 학급으로 시작할 수 없고, 목록의 modes가 화면에 알려 준다. PC-PTSD-5는 자체 번역 · 종이만 · 절단점 4."""
from app.services.builtin_assessments import read_definitions, sync_builtin_assessments
from app.services.scoring import administration_modes, score


def test_modes_default_and_declared():
    assert administration_modes({}) == ["onscreen", "paper"]
    assert administration_modes({"administration": []}) == ["onscreen", "paper"]
    assert administration_modes({"administration": ["paper"]}) == ["paper"]
    assert administration_modes({"administration": ["paper", "onscreen", "weird"]}) == ["onscreen", "paper"]   # 모르는 값은 버리고 순서는 고정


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
    on_screen = client.post("/api/runs", json={"student_id": student_id, "assessment_id": "pc_ptsd_5", "mode": "onscreen"}, headers=headers)
    assert on_screen.status_code == 422 and on_screen.json()["detail"] == "이 검사는 종이(면담)로만 실시합니다."
    paper = client.post("/api/runs", json={"student_id": student_id, "assessment_id": "pc_ptsd_5", "mode": "paper"}, headers=headers)
    assert paper.status_code == 201, paper.text
    listed = {one["id"]: one for one in client.get("/api/assessments", headers=headers).json()}
    assert listed["pc_ptsd_5"]["modes"] == ["paper"] and listed["phq_9"]["modes"] == ["onscreen", "paper"] and listed["pc_ptsd_5"]["printable"] is True
    session = client.post("/api/class-sessions", json={"assessment_id": "pc_ptsd_5", "grade": 2, "class_no": 1}, headers=headers)   # 학급 실시도 막힌다
    assert session.status_code == 422 and "종이(면담)" in session.json()["detail"]
    sheet = client.get("/api/assessments/pc_ptsd_5/sheet", headers=headers).json()
    assert len(sheet["items"]) == 5 and "자체 번역" in sheet["footer"]
