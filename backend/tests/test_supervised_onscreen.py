"""상담사 옆에서만 실시하는 검사의 화면 실시 시험 (F23-e). 지어낸 예시 검사(sample_interview.py)로 본다.

학생이 상담사의 PC에서 직접 답한다. 학생 화면에는 먼저 묻는 질문과 문항마다의 보기가 가고, 채점과 위기 알림은 종이 실시와 같다.
다른 기기에서 여는 코드와 학급 실시는 서버가 거절한다.
"""
import pytest

from app.services.builtin_assessments import sync_builtin_assessments
from sample_interview import ASSESSMENTS_DIR


@pytest.fixture(autouse=True)
def builtin_assessments(db):
    sync_builtin_assessments(db, ASSESSMENTS_DIR)
    db.commit()


def start(client, headers, mode, code="2-1-07"):
    rows = client.get("/api/students", headers=headers).json()
    student_id = next(row["id"] for row in rows if row["display_code"] == code)
    response = client.post("/api/runs", json={"student_id": student_id, "assessment_id": "sample_interview", "mode": mode}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_the_student_screen_gets_the_first_question_and_each_items_options(client, login_as):
    me = login_as("test@school.kr")

    on_screen = client.get(f"/api/runs/{start(client, me, 'onscreen')}/form", headers=me).json()
    paper = client.get(f"/api/runs/{start(client, me, 'paper', code='2-3-11')}/form", headers=me).json()

    assert on_screen["instruction"] == ""  # 학생 화면에는 안내문 없이 문항만
    assert on_screen["gate"] == {"text": "예시 질문: 이어서 물어볼 일이 있습니까?", "continue_values": [1], "value": None}  # 먼저 묻는 질문: '예'일 때만 문항으로
    assert paper["instruction"].startswith("학생이 검사지나 말로 답한 것을 입력합니다.") and paper["gate"] == on_screen["gate"]  # 상담사가 입력하는 화면도 이 질문부터 입력한다
    by_no = {item["no"]: item for item in on_screen["items"]}
    assert [option["label"] for option in by_no[3]["options"]] == ["전혀 없다", "어느 정도 있다", "매우 높다"]
    assert (by_no[2]["followup"], by_no[4]["followup"]) == ({"values": [1], "label": "무엇을 생각했습니까?"}, {"values": [1], "label": "무엇입니까?"})
    assert "options" not in by_no[1]  # 공통 보기를 쓰는 문항


def test_answers_on_the_screen_are_scored_and_alerted_like_paper(client, login_as):
    me = login_as("test@school.kr")
    run_id = start(client, me, "onscreen")

    assert client.put(f"/api/runs/{run_id}/gate", json={"value": 1}, headers=me).status_code == 204  # 먼저 묻는 질문에 '예'
    for no, body in {1: {"value": 0}, 2: {"value": 1, "note": "예시로 적은 말"}, 3: {"value": 2}, 4: {"value": 0}}.items():
        assert client.put(f"/api/runs/{run_id}/answers/{no}", json=body, headers=me).status_code == 204
    assert client.put(f"/api/runs/{run_id}/answers/3", json={"value": 5}, headers=me).status_code == 422  # 그 문항의 보기에 없는 값
    assert client.post(f"/api/runs/{run_id}/submit", headers=me).status_code == 204

    detail = client.get(f"/api/runs/{run_id}", headers=me).json()
    assert (detail["mode"], detail["band_label"], detail["crisis_flag"]) == ("onscreen", "높은 위험", True)
    assert [(alert["item_no"], alert["level"]) for alert in detail["alerts"]] == [(3, "crisis"), (4, "crisis")]
    assert next(item for item in detail["items"] if item["no"] == 2)["note"] == "예시로 적은 말"


def test_a_code_for_another_device_and_a_class_session_are_refused(client, login_as):
    me = login_as("test@school.kr")
    run_id = start(client, me, "onscreen")

    code = client.post(f"/api/runs/{run_id}/code", headers=me)
    assert (code.status_code, code.json()["detail"]) == (422, "이 검사는 상담사 옆에서만 실시합니다. 다른 기기에서 열 수 없습니다.")
    session = client.post("/api/class-sessions", json={"assessment_id": "sample_interview", "grade": 2, "class_no": 1}, headers=me)
    assert (session.status_code, session.json()["detail"]) == (422, "이 검사는 상담사 옆에서만 실시합니다. 학급 실시를 열 수 없습니다.")
