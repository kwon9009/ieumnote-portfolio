"""공개 검사 사용권 정리(F18-b, 결정 88): PHQ-9 · GAD-7은 Pfizer 공식 한국어판 문구 그대로, 정의는 채점 엔진 검사를 통과, PHQ-9 9번은 위기 문항, 결과 · 목록에 출처 한 줄"""
from app.services.builtin_assessments import read_definitions, sync_builtin_assessments
from app.services.scoring import check_definition, score


def test_definitions_are_official_korean_and_valid():
    by_id = {definition["id"]: definition for definition in read_definitions()}
    assert set(by_id) == {"cats_2", "gad_7", "p4_screener", "pc_ptsd_5", "phq_9", "phq_a"}   # F23-a: P4 Screener(저자 허락, 자체 번역, 종이 면담만)
    for definition in by_id.values():
        check_definition(definition)
    assert by_id["phq_9"]["items"][0]["text"] == "일 또는 여가 활동을 하는 데 흥미나 즐거움을 느끼지 못함"   # Pfizer PHQ9_Korean for Korea 그대로
    assert by_id["phq_9"]["items"][8]["text"].startswith("자신이 죽는 것이 더 낫다고 생각하거나")
    assert by_id["gad_7"]["items"][0]["text"] == "초조하거나 불안하거나 조마조마하게 느낀다"              # Pfizer GAD7_Korean for Korea 그대로
    assert by_id["gad_7"]["scale"][2]["label"] == "2주 중 절반 이상 방해 받았다"
    assert by_id["phq_9"]["license_confirmed"] is True and by_id["gad_7"]["license_confirmed"] is True and by_id["phq_a"]["license_confirmed"] is False
    assert by_id["pc_ptsd_5"]["administration"] == ["paper"] and by_id["pc_ptsd_5"]["print_marker_id"] == 32 and by_id["phq_a"]["print_allowed"] is True   # F18-c
    assert by_id["phq_9"]["print_allowed"] is True and by_id["phq_9"]["print_marker_id"] == 28   # 종이 검사지 표식(v3, F18-e): GAD-7 20~23 · PHQ-A 24~27 · PHQ-9 28~31 · PC-PTSD-5 32~35
    assert by_id["pc_ptsd_5"]["version"] == "1.2" and "·" not in by_id["pc_ptsd_5"]["items"][3]["text"]   # F18-e: 4번 문항의 나열을 말로
    assert "GLAD-PC" in by_id["phq_a"]["scoring"]["cutoff_note"] and "Richardson" in by_id["phq_a"]["scoring"]["cutoff_note"]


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
    assert "Pfizer" in listed["phq_9"]["source"] and "자체 번역" not in listed["phq_9"]["source"]
    student_id = client.get("/api/students", headers=headers).json()[0]["id"]
    run = client.post("/api/runs", json={"student_id": student_id, "assessment_id": "phq_9", "mode": "onscreen"}, headers=headers)
    assert run.status_code in (200, 201), run.text
    detail = client.get(f"/api/runs/{run.json()['id']}", headers=headers).json()
    assert detail["assessment"]["source"] == listed["phq_9"]["source"] and detail["assessment"]["cutoff"] == 10
