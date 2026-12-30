from datetime import date, timedelta

from app.core.clock import age_on, now_kst
from app.models import Student


def rows_by_code(client, headers):
    return {row["display_code"]: row for row in client.get("/api/students", headers=headers).json()}


def patch(client, headers, student_id, **body):
    return client.patch(f"/api/students/{student_id}", json=body, headers=headers)


def test_consent_is_saved_cleared_and_carried_on_every_student_shape(client, login_as, db):
    me = login_as("test@school.kr")
    a07 = rows_by_code(client, me)["2-1-07"]
    assert a07["consent_at"] is None

    saved = patch(client, me, a07["id"], consent_at="2026-03-04", consent_by="guardian")

    assert saved.status_code == 200
    assert (saved.json()["consent_at"], saved.json()["consent_by"]) == (
        "2026-03-04",
        "guardian",
    )
    assert rows_by_code(client, me)["2-1-07"]["consent_at"] == "2026-03-04"
    assert (
        client.get(f"/api/cases/{a07['latest_case']['id']}", headers=me).json()["student"]["consent_at"] == "2026-03-04"
    )
    assert client.get(f"/api/students/{a07['id']}", headers=me).json()["consent_by"] == "guardian"
    assert patch(client, me, a07["id"], name="강하루").json()["consent_at"] == "2026-03-04"
    assert patch(client, me, a07["id"], consent_by="student").json()["consent_at"] == "2026-03-04"
    assert patch(client, me, a07["id"], consent_at=None).status_code == 422

    cleared = patch(client, me, a07["id"], consent_at=None, consent_by=None)

    assert cleared.status_code == 200
    assert (cleared.json()["consent_at"], cleared.json()["consent_by"]) == (None, None)


def test_consent_date_and_person_go_together_and_date_is_not_in_the_future(client, login_as):
    me = login_as("test@school.kr")
    a07 = rows_by_code(client, me)["2-1-07"]["id"]
    today = now_kst().date()

    assert patch(client, me, a07, consent_at="2026-03-04").json()["detail"] == "동의일과 동의자를 함께 적어 주세요."
    assert patch(client, me, a07, consent_by="student").json()["detail"] == "동의일과 동의자를 함께 적어 주세요."
    assert patch(client, me, a07, consent_at="2026-03-04", consent_by="teacher").status_code == 422
    assert (
        patch(client, me, a07, consent_at=(today + timedelta(days=1)).isoformat(), consent_by="student").status_code
        == 422
    )
    assert patch(client, me, a07, consent_at="1999-12-31", consent_by="student").status_code == 422
    assert patch(client, me, a07, consent_at=today.isoformat(), consent_by="student").status_code == 200


def test_under_14_needs_a_guardian_and_birth_date_is_the_judge(client, login_as, db):
    me = login_as("test@school.kr")
    a07 = rows_by_code(client, me)["2-1-07"]["id"]
    assert patch(client, me, a07, birth_date="2012-09-10").status_code == 200

    refused = patch(client, me, a07, consent_at="2026-09-09", consent_by="student")

    assert refused.status_code == 422
    assert refused.json()["detail"] == "만 14세 미만은 보호자(법정대리인) 동의가 필요합니다."
    assert patch(client, me, a07, consent_at="2026-09-09", consent_by="guardian").status_code == 200
    assert patch(client, me, a07, consent_at="2026-09-10", consent_by="student").status_code == 200
    assert (
        patch(client, me, a07, consent_at="2012-09-09", consent_by="guardian").json()["detail"]
        == "동의일이 생년월일보다 앞입니다."
    )
    # 생년월일만 고쳐도 이미 적힌 동의를 다시 확인한다
    assert (
        patch(client, me, a07, birth_date="2012-09-11").json()["detail"]
        == "만 14세 미만은 보호자(법정대리인) 동의가 필요합니다."
    )
    assert patch(client, me, a07, birth_date="2026-10-01").json()["detail"] == "동의일이 생년월일보다 앞입니다."
    assert client.get(f"/api/students/{a07}", headers=me).json()["birth_date"] == "2012-09-10"
    # 함께 보낸 새 생년월일을 기준으로 확인한다
    assert (
        patch(client, me, a07, birth_date="2013-01-01", consent_at="2026-09-10", consent_by="student").status_code
        == 422
    )
    assert patch(client, me, a07, birth_date=None, consent_at="2026-09-10", consent_by="student").status_code == 200
    assert db.query(Student).filter_by(id=a07).one().birth_date is None


def test_consent_of_someone_elses_student_is_404(client, login_as):
    other = login_as("other@school.kr")
    theirs = rows_by_code(client, other)["1-1-02"]["id"]

    assert (
        patch(client, login_as("test@school.kr"), theirs, consent_at="2026-03-04", consent_by="guardian").status_code
        == 404
    )
    assert client.get(f"/api/students/{theirs}", headers=other).json()["consent_at"] is None


def test_under_14_flag_follows_the_birth_date_on_every_student_shape(client, login_as):
    me = login_as("test@school.kr")
    a07 = rows_by_code(client, me)["2-1-07"]
    assert a07["under_14"] is False

    assert patch(client, me, a07["id"], birth_date="2013-01-01").json()["under_14"] is True

    assert rows_by_code(client, me)["2-1-07"]["under_14"] is True
    assert client.get(f"/api/cases/{a07['latest_case']['id']}", headers=me).json()["student"]["under_14"] is True
    assert patch(client, me, a07["id"], birth_date="2011-01-01").json()["under_14"] is False
    assert patch(client, me, a07["id"], birth_date=None).json()["under_14"] is False


def test_age_counts_the_birthday_itself_and_feb_29():
    assert age_on(date(2012, 9, 10), date(2026, 9, 9)) == 13
    assert age_on(date(2012, 9, 10), date(2026, 9, 10)) == 14
    assert age_on(date(2012, 2, 29), date(2026, 2, 28)) == 13
    assert age_on(date(2012, 2, 29), date(2026, 3, 1)) == 14
