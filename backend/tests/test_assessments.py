"""검사 목록 주소 시험 (2-5 ①: 검사 시작 화면이 고를 수 있는 검사들)."""
import pytest

from app.models import Assessment, Counselor
from app.services.builtin_assessments import sync_builtin_assessments
from sample_interview import ASSESSMENTS_DIR


@pytest.fixture(autouse=True)
def builtin_assessments(db):
    """테스트 DB에 기본 제공 검사와 예시 면담 검사(sample_interview.py)를 올려 둔다 (seed와 같은 함수, 2-3)."""
    sync_builtin_assessments(db, ASSESSMENTS_DIR)
    db.commit()


def counselor_id(db, email):
    return db.query(Counselor).filter(Counselor.email == email).one().id


def test_list_requires_login(client):
    assert client.get("/api/assessments").status_code == 401


def test_builtin_assessments_are_listed_with_what_the_start_screen_needs(client, login_as):
    """기본 제공 검사마다 이름 · 주제 · 문항 수 · 대략 시간 · 위기 문항 여부. 문항 · 채점 규칙은 담지 않는다."""
    response = client.get("/api/assessments", headers=login_as("test@school.kr"))

    assert response.status_code == 200
    by_id = {row["id"]: row for row in response.json()}
    assert sorted(by_id) == ["cats_2", "gad_7", "pc_ptsd_5", "phq_9", "phq_a", "sample_interview"]   # F18-b: PHQ-9(한국어 공식판), F18-c: PC-PTSD-5(자체 번역, 종이만), F19-a: CATS-2(자체 번역), 시험용 예시 면담 검사
    assert {key: by_id["phq_a"][key] for key in ("name", "topic", "item_count", "minutes", "has_crisis_item", "builtin")} == {
        "name": "PHQ-A", "topic": "우울", "item_count": 9, "minutes": 5, "has_crisis_item": True, "builtin": True}
    assert (by_id["gad_7"]["item_count"], by_id["gad_7"]["has_crisis_item"]) == (7, False)
    assert set(by_id["phq_a"]) == {"id", "name", "full_name", "topic", "item_count", "minutes", "has_crisis_item", "builtin", "printable", "interview", "interview_sheet",
                                   "source", "modes", "supervised"}
    assert [row["id"] for row in by_id.values() if row["interview"]] == ["sample_interview"]   # 면담형 검사(F23-a): 상담사가 묻고 바로 입력한다
    assert [row["id"] for row in by_id.values() if row["interview_sheet"]] == ["sample_interview"]   # 면담 검사지(F23-b): 종이로 뽑아 손으로 적는 양식
    assert (by_id["gad_7"]["printable"], by_id["phq_9"]["printable"], by_id["phq_a"]["printable"]) == (True, True, True)  # 인쇄용 검사지(F8): PHQ-A도 인쇄(F18-c, 결정 89 — 바닥글에 '자체 번역')
    assert (by_id["phq_a"]["modes"], by_id["pc_ptsd_5"]["modes"]) == (["onscreen", "paper"], ["paper"])   # 허용 실시 방식(F18-c)
    assert "Pfizer" in by_id["gad_7"]["source"] and by_id["phq_9"]["has_crisis_item"] is True   # 출처 한 줄(F18-b) · PHQ-9 9번 위기 문항


def test_only_usable_assessments_are_listed(client, login_as, db):
    """목록 = 시작할 수 있는 검사(검사 시작과 같은 조건): 사용 중지 · 남이 등록한 검사는 빠지고, 내가 등록한 검사는 기본 제공 다음에."""
    db.add_all([
        Assessment(id="my_scale", name="내가 등록한 검사", definition={"items": [{"no": 1, "text": "?"}]}, version="1",
                   owner_id=counselor_id(db, "test@school.kr"), visibility="private"),
        Assessment(id="others_scale", name="남이 등록한 검사", definition={"items": []}, version="1",
                   owner_id=counselor_id(db, "other@school.kr"), visibility="private"),
    ])
    db.get(Assessment, "gad_7").status = "retired"
    db.commit()

    rows = client.get("/api/assessments", headers=login_as("test@school.kr")).json()

    assert [(row["id"], row["builtin"]) for row in rows] == [("cats_2", True), ("pc_ptsd_5", True), ("phq_9", True), ("phq_a", True), ("sample_interview", True), ("my_scale", False)]
