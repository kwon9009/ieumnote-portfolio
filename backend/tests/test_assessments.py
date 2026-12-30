import pytest
from sample_interview import ASSESSMENTS_DIR

from app.models import Assessment, Counselor
from app.services.builtin_assessments import sync_builtin_assessments


@pytest.fixture(autouse=True)
def builtin_assessments(db):
    """기본 제공 검사와 예시 면담 검사를 넣는다."""
    sync_builtin_assessments(db, ASSESSMENTS_DIR)
    db.commit()


def counselor_id(db, email):
    return db.query(Counselor).filter(Counselor.email == email).one().id


def test_list_requires_login(client):
    assert client.get("/api/assessments").status_code == 401


def test_builtin_assessments_are_listed_with_what_the_start_screen_needs(client, login_as):
    response = client.get("/api/assessments", headers=login_as("test@school.kr"))

    assert response.status_code == 200
    by_id = {row["id"]: row for row in response.json()}
    assert sorted(by_id) == ["cats_2", "gad_7", "pc_ptsd_5", "phq_9", "phq_a", "sample_interview"]
    assert {
        key: by_id["phq_a"][key] for key in ("name", "topic", "item_count", "minutes", "has_crisis_item", "builtin")
    } == {"name": "PHQ-A", "topic": "우울", "item_count": 9, "minutes": 5, "has_crisis_item": True, "builtin": True}
    assert (by_id["gad_7"]["item_count"], by_id["gad_7"]["has_crisis_item"]) == (7, False)
    assert set(by_id["phq_a"]) == {
        "id",
        "name",
        "full_name",
        "topic",
        "item_count",
        "minutes",
        "has_crisis_item",
        "builtin",
        "printable",
        "interview",
        "interview_sheet",
        "source",
        "modes",
        "supervised",
    }
    assert [row["id"] for row in by_id.values() if row["interview"]] == ["sample_interview"]
    assert [row["id"] for row in by_id.values() if row["interview_sheet"]] == ["sample_interview"]
    assert (by_id["gad_7"]["printable"], by_id["phq_9"]["printable"], by_id["phq_a"]["printable"]) == (True, True, True)
    assert (by_id["phq_a"]["modes"], by_id["pc_ptsd_5"]["modes"]) == (["onscreen", "paper"], ["paper"])
    assert "Pfizer" in by_id["gad_7"]["source"]
    assert by_id["phq_9"]["has_crisis_item"] is True


def test_only_usable_assessments_are_listed(client, login_as, db):
    db.add_all(
        [
            Assessment(
                id="my_scale",
                name="내가 등록한 검사",
                definition={"items": [{"no": 1, "text": "?"}]},
                version="1",
                owner_id=counselor_id(db, "test@school.kr"),
                visibility="private",
            ),
            Assessment(
                id="others_scale",
                name="남이 등록한 검사",
                definition={"items": []},
                version="1",
                owner_id=counselor_id(db, "other@school.kr"),
                visibility="private",
            ),
        ]
    )
    db.get(Assessment, "gad_7").status = "retired"
    db.commit()

    rows = client.get("/api/assessments", headers=login_as("test@school.kr")).json()

    assert [(row["id"], row["builtin"]) for row in rows] == [
        ("cats_2", True),
        ("pc_ptsd_5", True),
        ("phq_9", True),
        ("phq_a", True),
        ("sample_interview", True),
        ("my_scale", False),
    ]
