"""공개 검사의 문구와 출처. PHQ-9와 GAD-7은 Pfizer 공식 한국어판 그대로여야 한다."""

from app.services.builtin_assessments import read_definitions, sync_builtin_assessments
from app.services.scoring import check_definition, score


def test_definitions_are_official_korean_and_valid():
    by_id = {definition["id"]: definition for definition in read_definitions()}
    assert set(by_id) == {"cats_2", "gad_7", "pc_ptsd_5", "phq_9", "phq_a"}
    for definition in by_id.values():
        check_definition(definition)
    assert by_id["phq_9"]["items"][0]["text"] == "일 또는 여가 활동을 하는 데 흥미나 즐거움을 느끼지 못함"
    assert by_id["phq_9"]["items"][8]["text"].startswith("자신이 죽는 것이 더 낫다고 생각하거나")
    assert by_id["gad_7"]["items"][0]["text"] == "초조하거나 불안하거나 조마조마하게 느낀다"
    assert by_id["gad_7"]["scale"][2]["label"] == "2주 중 절반 이상 방해 받았다"
    assert by_id["phq_9"]["license_confirmed"] is True
    assert by_id["gad_7"]["license_confirmed"] is True
    assert by_id["phq_a"]["license_confirmed"] is True
    assert by_id["pc_ptsd_5"]["administration"] == ["paper"]
    assert by_id["pc_ptsd_5"]["print_marker_id"] == 32
    assert by_id["phq_a"]["print_allowed"] is True
    assert by_id["phq_9"]["print_allowed"] is True
    assert by_id["phq_9"]["print_marker_id"] == 28
    assert by_id["pc_ptsd_5"]["version"] == "1.2"
    assert "·" not in by_id["pc_ptsd_5"]["items"][3]["text"]
    assert "GLAD-PC" in by_id["phq_a"]["scoring"]["cutoff_note"]
    assert "Richardson" in by_id["phq_a"]["scoring"]["cutoff_note"]


def test_phq9_item9_is_crisis_regardless_of_total():
    definition = {d["id"]: d for d in read_definitions()}["phq_9"]
    result = score(definition, [{"no": no, "value": 1 if no == 9 else 0} for no in range(1, 10)])
    assert (result.total, result.band_label, result.crisis, result.crisis_items) == (1, "정상 수준", True, [9])
    result = score(definition, [{"no": no, "value": 2} for no in range(1, 9)] + [{"no": 9, "value": 0}])
    assert (result.total, result.band_label, result.crisis) == (16, "다소 심한 수준", False)


def test_source_line_in_list_and_result(client, db, login_as):
    sync_builtin_assessments(db)
    db.commit()
    headers = login_as("test@school.kr")
    listed = {one["id"]: one for one in client.get("/api/assessments", headers=headers).json()}
    assert "Pfizer" in listed["phq_9"]["source"]
    assert "자체 번역" not in listed["phq_9"]["source"]
    student_id = client.get("/api/students", headers=headers).json()[0]["id"]
    run = client.post(
        "/api/runs", json={"student_id": student_id, "assessment_id": "phq_9", "mode": "onscreen"}, headers=headers
    )
    assert run.status_code == 201, run.text
    detail = client.get(f"/api/runs/{run.json()['id']}", headers=headers).json()
    assert detail["assessment"]["source"] == listed["phq_9"]["source"]
    assert detail["assessment"]["cutoff"] == 10
