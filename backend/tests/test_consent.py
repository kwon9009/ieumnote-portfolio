# test_consent.py : 상담 동의 칸 (P5-6, 결정 22) — 동의일 · 동의자를 적고 지우기, 만 14세 미만은 보호자 동의, 모든 학생 모양에 consent_at
from datetime import date, timedelta

from app.core.clock import age_on, now_kst
from app.models import Student


def rows_by_code(client, headers):
    return {row["display_code"]: row for row in client.get("/api/students", headers=headers).json()}


def patch(client, headers, student_id, **body):
    return client.patch(f"/api/students/{student_id}", json=body, headers=headers)


def test_consent_is_saved_cleared_and_carried_on_every_student_shape(client, login_as, db):
    """동의일 · 동의자를 적으면 상세에 둘 다, 목록 · 케이스의 학생 모양에는 동의일이 실린다(머리 태그용). null 둘을 보내면 지워진다."""
    me = login_as("test@school.kr")
    a07 = rows_by_code(client, me)["2-1-07"]
    assert a07["consent_at"] is None

    saved = patch(client, me, a07["id"], consent_at="2026-03-04", consent_by="guardian")

    assert saved.status_code == 200 and (saved.json()["consent_at"], saved.json()["consent_by"]) == ("2026-03-04", "guardian")
    assert rows_by_code(client, me)["2-1-07"]["consent_at"] == "2026-03-04"
    assert client.get(f"/api/cases/{a07['latest_case']['id']}", headers=me).json()["student"]["consent_at"] == "2026-03-04"
    assert client.get(f"/api/students/{a07['id']}", headers=me).json()["consent_by"] == "guardian"
    assert patch(client, me, a07["id"], name="강하루").json()["consent_at"] == "2026-03-04"  # 다른 칸만 고치면 그대로
    assert patch(client, me, a07["id"], consent_by="student").json()["consent_at"] == "2026-03-04"  # 동의자만 바꿔도 동의일은 그대로
    assert patch(client, me, a07["id"], consent_at=None).status_code == 422  # 하나만 비우면 422 — 둘 다 null일 때만 비운다

    cleared = patch(client, me, a07["id"], consent_at=None, consent_by=None)

    assert cleared.status_code == 200 and (cleared.json()["consent_at"], cleared.json()["consent_by"]) == (None, None)


def test_consent_date_and_person_go_together_and_date_is_not_in_the_future(client, login_as):
    me = login_as("test@school.kr")
    a07 = rows_by_code(client, me)["2-1-07"]["id"]
    today = now_kst().date()  # 요청 때 재는 오늘과 같은 시계 — 자정을 넘겨도 어긋나지 않게

    assert patch(client, me, a07, consent_at="2026-03-04").json()["detail"] == "동의일과 동의자를 함께 적어 주세요."
    assert patch(client, me, a07, consent_by="student").json()["detail"] == "동의일과 동의자를 함께 적어 주세요."
    assert patch(client, me, a07, consent_at="2026-03-04", consent_by="teacher").status_code == 422
    assert patch(client, me, a07, consent_at=(today + timedelta(days=1)).isoformat(), consent_by="student").status_code == 422
    assert patch(client, me, a07, consent_at="1999-12-31", consent_by="student").status_code == 422
    assert patch(client, me, a07, consent_at=today.isoformat(), consent_by="student").status_code == 200  # 오늘은 된다


def test_under_14_needs_a_guardian_and_birth_date_is_the_judge(client, login_as, db):
    """생년월일이 있으면 동의일 기준 나이로 — 만 14세 미만의 '학생 본인'은 422(법 제22조의2), 보호자는 된다. 14세 생일 당일부터는 본인도 된다. 생년월일을 모르면 막지 않는다."""
    me = login_as("test@school.kr")
    a07 = rows_by_code(client, me)["2-1-07"]["id"]
    assert patch(client, me, a07, birth_date="2012-09-10").status_code == 200  # 2026-09-09까지 만 13세

    refused = patch(client, me, a07, consent_at="2026-09-09", consent_by="student")

    assert refused.status_code == 422 and refused.json()["detail"] == "만 14세 미만은 보호자(법정대리인) 동의가 필요합니다."
    assert patch(client, me, a07, consent_at="2026-09-09", consent_by="guardian").status_code == 200
    assert patch(client, me, a07, consent_at="2026-09-10", consent_by="student").status_code == 200  # 만 14세 생일
    assert patch(client, me, a07, consent_at="2012-09-09", consent_by="guardian").json()["detail"] == "동의일이 생년월일보다 앞입니다."
    # 생년월일만 고쳐도 적힌 동의를 다시 본다(검토) — 하루 늦춰 만 13세가 되면 '학생 본인' 동의가 어긋나고, 동의일 뒤의 생년월일도 안 된다. 거절된 고치기는 남지 않는다
    assert patch(client, me, a07, birth_date="2012-09-11").json()["detail"] == "만 14세 미만은 보호자(법정대리인) 동의가 필요합니다."
    assert patch(client, me, a07, birth_date="2026-10-01").json()["detail"] == "동의일이 생년월일보다 앞입니다."
    assert client.get(f"/api/students/{a07}", headers=me).json()["birth_date"] == "2012-09-10"
    # 생년월일을 함께 고치는 한 요청에서도 같은 기준 — 바뀐 생년월일로 본다
    assert patch(client, me, a07, birth_date="2013-01-01", consent_at="2026-09-10", consent_by="student").status_code == 422
    assert patch(client, me, a07, birth_date=None, consent_at="2026-09-10", consent_by="student").status_code == 200  # 모르면 막지 않는다
    assert db.query(Student).filter_by(id=a07).one().birth_date is None


def test_consent_of_someone_elses_student_is_404(client, login_as):
    other = login_as("other@school.kr")
    theirs = rows_by_code(client, other)["1-1-02"]["id"]

    assert patch(client, login_as("test@school.kr"), theirs, consent_at="2026-03-04", consent_by="guardian").status_code == 404
    assert client.get(f"/api/students/{theirs}", headers=other).json()["consent_at"] is None


def test_under_14_flag_follows_the_birth_date_on_every_student_shape(client, login_as):
    """생년월일이 있고 오늘 만 14세 미만이면 under_14 — 머리 태그가 '보호자 동의 확인 전'이 되고 칸이 '학생 본인'을 막는다. 모르면 false."""
    me = login_as("test@school.kr")
    a07 = rows_by_code(client, me)["2-1-07"]
    assert a07["under_14"] is False

    assert patch(client, me, a07["id"], birth_date="2013-01-01").json()["under_14"] is True

    assert rows_by_code(client, me)["2-1-07"]["under_14"] is True
    assert client.get(f"/api/cases/{a07['latest_case']['id']}", headers=me).json()["student"]["under_14"] is True
    assert patch(client, me, a07["id"], birth_date="2011-01-01").json()["under_14"] is False
    assert patch(client, me, a07["id"], birth_date=None).json()["under_14"] is False


def test_age_counts_the_birthday_itself_and_feb_29():
    assert age_on(date(2012, 9, 10), date(2026, 9, 9)) == 13 and age_on(date(2012, 9, 10), date(2026, 9, 10)) == 14
    assert age_on(date(2012, 2, 29), date(2026, 2, 28)) == 13 and age_on(date(2012, 2, 29), date(2026, 3, 1)) == 14  # 평년엔 3월 1일부터
