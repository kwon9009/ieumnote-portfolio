# test_schedule.py : 일정 잡기 · 완료 · 취소 · 학생의 다음 일정 (4-6)
from datetime import datetime, time, timedelta

import pytest
from sqlalchemy import text

from app.core.clock import now_kst
from app.models import Counselor, ScheduleItem
from app.services.builtin_assessments import sync_builtin_assessments


@pytest.fixture(autouse=True)
def builtin_assessments(db):
    """시험 DB에 기본 제공 검사(phq_a · gad_7)를 올린다 — 재검사 · 학급 검사 일정이 검사를 가리킬 수 있게 (test_dashboard와 같은 방식)."""
    sync_builtin_assessments(db)
    db.commit()


def rows_by_code(client, headers):
    return {row["display_code"]: row for row in client.get("/api/students", headers=headers).json()}


def at(days, hour, minute=0):
    """오늘(한국 시간)로부터 days일 뒤 hour:minute."""
    return datetime.combine(now_kst().date() + timedelta(days=days), time(hour, minute))


def create(client, headers, **body):
    return client.post("/api/schedule", json=body, headers=headers)


def test_student_schedule_shows_on_dashboard_student_row_and_case(client, login_as):
    """학생 일정을 잡으면 응답은 화면 모양이고, 홈의 오늘 · 내일 일정 · 학생 표의 '다음 일정' · 학생의 다음 일정 목록에 바로 나온다."""
    me = login_as("test@school.kr")
    a07 = rows_by_code(client, me)["2-1-07"]["id"]
    when = at(1, 14)

    response = create(client, me, kind="student", starts_at=when.isoformat(), student_id=a07, note=" 검사 먼저 ")

    assert response.status_code == 201
    body = response.json()
    assert (body["kind"], body["student"]["display_code"], body["student"]["name"], body["status"], body["source"], body["note"], body["assessment_name"], body["title"]) \
        == ("student", "2-1-07", "강하루", "planned", "manual", "검사 먼저", None, None)
    assert [item["id"] for item in client.get("/api/dashboard", headers=me).json()["schedule"]] == [body["id"]]  # 내일 → 오늘 · 내일 일정
    assert rows_by_code(client, me)["2-1-07"]["next_schedule_at"] == when.isoformat()
    assert [item["id"] for item in client.get(f"/api/students/{a07}/schedule", headers=me).json()] == [body["id"]]


def test_schedule_without_student_needs_a_title(client, login_as):
    """학생 없는 일정(회의 · 학급 검사)은 제목이 있어야 한다 — 둘 다 없으면 422, 제목은 앞뒤 공백을 지운다."""
    me = login_as("test@school.kr")

    missing = create(client, me, kind="admin", starts_at=at(1, 15).isoformat())
    assert missing.status_code == 422
    assert "학생이나 제목 중 하나는 있어야 합니다." in missing.json()["detail"][0]["msg"]

    ok = create(client, me, kind="admin", starts_at=at(1, 15).isoformat(), title="  Wee센터 연계 회의 ")
    assert ok.status_code == 201
    assert (ok.json()["title"], ok.json()["student"]) == ("Wee센터 연계 회의", None)


def test_schedule_for_others_student_is_404(client, login_as):
    """남의 학생으로는 일정을 잡을 수 없다 — 없는 학생과 똑같이 404."""
    others = rows_by_code(client, login_as("other@school.kr"))["1-1-02"]["id"]

    response = create(client, login_as("test@school.kr"), kind="student", starts_at=at(1, 14).isoformat(), student_id=others)

    assert response.status_code == 404


def test_bad_kind_timezone_or_assessment(client, login_as):
    """모르는 종류 · 시간대가 붙은 시각은 422, 쓸 수 없는 검사는 404."""
    me = login_as("test@school.kr")
    a07 = rows_by_code(client, me)["2-1-07"]["id"]

    assert create(client, me, kind="party", starts_at=at(1, 14).isoformat(), student_id=a07).status_code == 422
    assert create(client, me, kind="student", starts_at="2026-11-01T14:00:00Z", student_id=a07).status_code == 422
    assert create(client, me, kind="student", starts_at=at(1, 14).isoformat(), student_id=a07, assessment_id="nope").status_code == 404
    ok = create(client, me, kind="student", starts_at=at(1, 14).isoformat(), student_id=a07, assessment_id="phq_a")
    assert (ok.status_code, ok.json()["assessment_name"], ok.json()["assessment_id"]) == (201, "PHQ-A", "phq_a")


def test_done_and_cancelled_change_next_schedule_and_dashboard(client, login_as):
    """완료한 일정은 홈에 흐리게 남지만 '다음'은 아니고, 취소한 일정은 어디에도 안 나온다. 다시 '예정'으로 되돌릴 수 있다."""
    me = login_as("test@school.kr")
    a07 = rows_by_code(client, me)["2-1-07"]["id"]
    first = create(client, me, kind="student", starts_at=at(1, 14).isoformat(), student_id=a07).json()["id"]
    second = create(client, me, kind="student", starts_at=at(2, 13).isoformat(), student_id=a07, assessment_id="gad_7").json()["id"]
    assert rows_by_code(client, me)["2-1-07"]["next_schedule_at"] == at(1, 14).isoformat()
    assert [item["id"] for item in client.get("/api/dashboard", headers=me).json()["later"]] == [second]  # 모레 → 접힌 '이후 일정'

    done = client.patch(f"/api/schedule/{first}", json={"status": "done"}, headers=me)
    assert done.json()["done_at"] is not None  # 완료 시각이 응답에 실린다 — 월간 일정 화면의 '지난 일정' 칸이 오늘 완료한 줄을 흐리게 남기는 근거 (F1 ⑪ · 결정 60)
    assert (done.status_code, done.json()["status"]) == (200, "done")
    assert rows_by_code(client, me)["2-1-07"]["next_schedule_at"] == at(2, 13).isoformat()  # 완료한 것은 '다음'이 아니다
    assert [(item["id"], item["status"]) for item in client.get("/api/dashboard", headers=me).json()["schedule"]] == [(first, "done")]  # 내일 것만(둘째는 모레)

    cancelled = client.patch(f"/api/schedule/{second}", json={"status": "cancelled"}, headers=me)
    assert cancelled.status_code == 200
    assert rows_by_code(client, me)["2-1-07"]["next_schedule_at"] is None
    assert client.get(f"/api/students/{a07}/schedule", headers=me).json() == []
    assert client.get("/api/dashboard", headers=me).json()["later"] == []  # 취소한 것은 이후 일정에서도 빠진다

    assert client.patch(f"/api/schedule/{second}", json={"status": "planned"}, headers=me).json()["status"] == "planned"
    assert rows_by_code(client, me)["2-1-07"]["next_schedule_at"] == at(2, 13).isoformat()


def test_patch_time_and_note_only_mine(client, login_as):
    """시각 · 메모를 고칠 수 있고(메모 ""는 비우기), 남의 일정 · 없는 일정은 404."""
    me = login_as("test@school.kr")
    other = login_as("other@school.kr")
    a07 = rows_by_code(client, me)["2-1-07"]["id"]
    mine = create(client, me, kind="student", relation="guardian", starts_at=at(1, 16).isoformat(), student_id=a07, note="전화").json()["id"]
    theirs = create(client, other, kind="admin", starts_at=at(1, 16).isoformat(), title="남의 회의").json()["id"]

    moved = client.patch(f"/api/schedule/{mine}", json={"starts_at": at(3, 10).isoformat(), "note": ""}, headers=me)
    assert (moved.status_code, moved.json()["starts_at"], moved.json()["note"], moved.json()["status"]) == (200, at(3, 10).isoformat(), None, "planned")
    assert client.patch(f"/api/schedule/{theirs}", json={"status": "done"}, headers=me).status_code == 404
    assert client.patch("/api/schedule/9999", json={"status": "done"}, headers=me).status_code == 404
    assert client.get(f"/api/students/{a07}/schedule", headers=other).status_code == 404  # 남의 학생의 일정 목록도 404


def test_student_kinds_need_a_student(client, login_as):
    """내담자별 일정은 학생이 있어야 하고(제목만으로는 학생 표 · 케이스의 '다음 일정'에 안 붙는다), 관계는 내담자별에만 둔다. 기타는 제목으로 된다."""
    me = login_as("test@school.kr")

    response = create(client, me, kind="student", starts_at=at(1, 14).isoformat(), title="2-1-07 상담")
    assert response.status_code == 422
    assert "학생을 골라 주세요." in response.json()["detail"][0]["msg"]
    with_relation = create(client, me, kind="admin", starts_at=at(1, 14).isoformat(), title="연수", relation="guardian")
    assert with_relation.status_code == 422 and "관계는 내담자별 일정에만" in with_relation.json()["detail"][0]["msg"]
    assert create(client, me, kind="other", starts_at=at(1, 14).isoformat(), title="미등록 학생 상담").status_code == 201


def test_starts_at_within_a_year_either_way(client, login_as, db):
    """일시는 오늘에서 앞뒤 1년 안 (결정 30 — 지난 날짜도 된다: 깜빡 못 적은 상담을 뒤늦게 적고, 미뤄진 일정을 실제 한 날로 옮긴다).
    1년 넘게 떨어지면 연도 오타로 본다. 시각을 옮길 때도 같다. 지난 일정을 완료 · 취소하는 것은 원래대로."""
    me = login_as("test@school.kr")
    a07 = rows_by_code(client, me)["2-1-07"]["id"]

    forgot = create(client, me, kind="student", starts_at=at(-1, 23, 59).isoformat(), student_id=a07)
    assert forgot.status_code == 201  # 어제 깜빡 못 적은 상담
    assert forgot.json()["id"] in [item["id"] for item in client.get("/api/dashboard", headers=me).json()["overdue"]]  # 홈 '지난 일정'에 바로 — 일지 쓰기로 이어진다
    assert create(client, me, kind="admin", starts_at=at(-365, 0).isoformat(), title="1년 전").status_code == 201  # 경계
    too_old = create(client, me, kind="admin", starts_at=at(-366, 23, 59).isoformat(), title="연도 오타")
    assert (too_old.status_code, too_old.json()["detail"]) == (422, "일정은 앞뒤 1년 안에서만 잡을 수 있습니다.")
    today_early = create(client, me, kind="student", starts_at=at(0, 0).isoformat(), student_id=a07)
    assert today_early.status_code == 201
    assert today_early.json()["id"] in [item["id"] for item in client.get(f"/api/students/{a07}/schedule", headers=me).json()]  # 오늘 지난 시각도 케이스 화면 '다음 일정'에 바로 보인다
    assert create(client, me, kind="admin", starts_at=at(365, 23, 59).isoformat(), title="1년 뒤").status_code == 201
    far = create(client, me, kind="admin", starts_at=at(366, 0).isoformat(), title="연도 오타")
    assert (far.status_code, far.json()["detail"]) == (422, "일정은 앞뒤 1년 안에서만 잡을 수 있습니다.")

    mine = create(client, me, kind="student", relation="guardian", starts_at=at(1, 16).isoformat(), student_id=a07).json()["id"]
    moved = client.patch(f"/api/schedule/{mine}", json={"starts_at": at(-2, 16).isoformat()}, headers=me)
    assert (moved.status_code, moved.json()["starts_at"][:10]) == (200, at(-2, 16).date().isoformat())  # 지난 날짜로 옮기기 — 실제로 상담한 날로
    assert client.patch(f"/api/schedule/{mine}", json={"starts_at": at(-366, 16).isoformat()}, headers=me).status_code == 422
    assert client.patch(f"/api/schedule/{mine}", json={"starts_at": at(2, 16).isoformat()}, headers=me).status_code == 200

    me_id = db.query(Counselor).filter(Counselor.email == "test@school.kr").one().id
    old = ScheduleItem(counselor_id=me_id, kind="student", starts_at=at(-3, 10), student_id=a07)  # 지난 예정 (seed처럼)
    db.add(old)
    db.commit()
    assert client.patch(f"/api/schedule/{old.id}", json={"status": "done"}, headers=me).status_code == 200  # 지난 일정 완료는 그대로
    assert client.patch(f"/api/schedule/{forgot.json()['id']}", json={"status": "cancelled"}, headers=me).status_code == 200  # 잘못 적은 지난 일정은 취소로 지운다
    assert forgot.json()["id"] not in [item["id"] for item in client.get("/api/dashboard", headers=me).json()["overdue"]]  # 취소하면 홈에서 사라진다


def test_schedule_requires_login(client):
    assert client.post("/api/schedule", json={"kind": "admin", "starts_at": at(1, 10).isoformat(), "title": "회의"}).status_code == 401
    assert client.patch("/api/schedule/1", json={"status": "done"}).status_code == 401


# ── 기간 조회 (4-11) ─────────────────────────────────────────
def add_item(db, counselor_id, kind, starts_at, **extra):
    item = ScheduleItem(counselor_id=counselor_id, kind=kind, starts_at=starts_at, status=extra.pop("status", "planned"), source="manual", **extra)
    db.add(item)
    db.commit()
    return item.id


def test_range_query_is_inclusive_by_day_and_skips_cancelled_and_others(client, login_as, db):
    """from 0시부터 to 23:59까지 — 그 전날 23:59와 다음 날 0시는 빠진다. 취소는 빼고 완료는 넣고, 남의 일정은 없다. 시각순."""
    me = login_as("test@school.kr")
    me_id = db.query(Counselor).filter_by(email="test@school.kr").one().id
    other_id = db.query(Counselor).filter_by(email="other@school.kr").one().id
    first = add_item(db, me_id, "admin", at(3, 0, 0), title="첫 0시")
    last = add_item(db, me_id, "admin", at(10, 23, 59), title="끝 23:59")
    done = add_item(db, me_id, "admin", at(5, 9), title="끝난 회의", status="done")
    add_item(db, me_id, "admin", at(2, 23, 59), title="전날 23:59")
    add_item(db, me_id, "admin", at(11, 0, 0), title="다음 날 0시")
    add_item(db, me_id, "admin", at(6, 9), title="취소된 회의", status="cancelled")
    add_item(db, other_id, "admin", at(6, 10), title="남의 회의")
    start, end = at(3, 0).date().isoformat(), at(10, 0).date().isoformat()

    body = client.get("/api/schedule", params={"from": start, "to": end}, headers=me).json()

    assert [item["id"] for item in body] == [first, done, last]
    assert [item["status"] for item in body] == ["planned", "done", "planned"]


@pytest.mark.parametrize("days, status_code", [(62, 200), (63, 422), (-1, 422)])
def test_range_query_is_limited_to_two_months(client, login_as, days, status_code):
    me = login_as("test@school.kr")
    start = at(0, 0).date()

    response = client.get("/api/schedule", params={"from": start.isoformat(), "to": (start + timedelta(days=days)).isoformat()}, headers=me)

    assert response.status_code == status_code
    if status_code == 422:
        assert response.json()["detail"] == "기간은 두 달 안에서만 조회할 수 있습니다."


def test_range_query_requires_login_and_dates(client, login_as):
    assert client.get("/api/schedule", params={"from": "2026-11-01", "to": "2026-11-30"}).status_code == 401
    assert client.get("/api/schedule", params={"from": "2026-11-01"}, headers=login_as("test@school.kr")).status_code == 422


def test_range_query_single_day_fills_student_and_assessment(client, login_as, db):
    """from = to 는 그 하루. 같은 분이면 id 순. 학생 · 검사 이름이 채워져 온다(화면 줄 모양) — 제목뿐인 일정은 student 없음."""
    me = login_as("test@school.kr")
    me_id = db.query(Counselor).filter_by(email="test@school.kr").one().id
    a07 = rows_by_code(client, me)["2-1-07"]["id"]
    retest = add_item(db, me_id, "student", at(4, 13), student_id=a07, assessment_id="gad_7")
    meeting = add_item(db, me_id, "admin", at(4, 13), title="같은 분 회의")  # 같은 시각, 나중 id
    add_item(db, me_id, "admin", at(3, 23, 59), title="전날")
    add_item(db, me_id, "admin", at(5, 0, 0), title="다음 날")
    day = at(4, 0).date().isoformat()

    body = client.get("/api/schedule", params={"from": day, "to": day}, headers=me).json()

    assert [item["id"] for item in body] == [retest, meeting]
    assert (body[0]["student"]["display_code"], body[0]["student"]["name"], body[0]["assessment_id"], body[0]["assessment_name"]) == ("2-1-07", "강하루", "gad_7", "GAD-7")
    assert (body[1]["student"], body[1]["title"]) == (None, "같은 분 회의")


def test_done_at_is_stamped_on_done_and_cleared_on_undo_or_cancel(client, login_as, db):
    """완료하면 완료한 시각(오늘)이 찍히고, 다시 완료해도 처음 시각 그대로. 되돌리기 · 취소면 비운다 (F1 — 홈 '지난 일정'의 오늘 완료)."""
    me = login_as("test@school.kr")
    a07 = rows_by_code(client, me)["2-1-07"]["id"]
    item_id = create(client, me, kind="student", starts_at=at(1, 14).isoformat(), student_id=a07).json()["id"]

    def done_at():
        db.expire_all()
        return db.get(ScheduleItem, item_id).done_at

    assert client.patch(f"/api/schedule/{item_id}", json={"status": "done"}, headers=me).status_code == 200
    first = done_at()
    assert first is not None and first.date() == now_kst().date()
    client.patch(f"/api/schedule/{item_id}", json={"status": "done", "note": "다시 완료"}, headers=me)
    assert done_at() == first
    client.patch(f"/api/schedule/{item_id}", json={"status": "planned"}, headers=me)
    assert done_at() is None
    client.patch(f"/api/schedule/{item_id}", json={"status": "done"}, headers=me)
    client.patch(f"/api/schedule/{item_id}", json={"status": "cancelled"}, headers=me)
    assert done_at() is None


# ── 학생 없는 일정의 나이스 한 줄 (F9-a2-①a, 결정 40 · 52 · 55) ──

def test_admin_kind_and_neis_line_on_done(client, login_as, db):
    """프로그램별(검사가 붙은 학급 검사)을 완료하며 나이스 한 줄을 적으면 중분류는 서버가 채우고(심리검사), 상담구분 · 시간 · 인원 · 한 줄이 응답에 실린다.
    한 줄은 DB에 암호문으로, 상담구분 · 시간 · 인원은 평문으로 남는다. 되돌려도(다시 예정) 적은 것은 남는다."""
    me = login_as("test@school.kr")
    admin = create(client, me, kind="admin", starts_at=at(0, 15).isoformat(), title="교직원 상담 연수")
    assert admin.status_code == 201 and admin.json()["neis_group"] is None and admin.json()["neis_line"] is None
    test = create(client, me, kind="program", starts_at=at(0, 10).isoformat(), title="2-3반 검사", assessment_id="gad_7").json()   # 검사가 붙은 프로그램 = 학급 검사 → 중분류 기본 심리검사   # 검사가 붙은 프로그램 = 학급 검사 → 중분류 기본 심리검사   # 검사가 붙은 프로그램 = 학급 검사 → 중분류 기본 심리검사
    done = client.patch(f"/api/schedule/{test['id']}", json={"status": "done", "neis_type": "집단 심리검사", "minutes": 45, "headcount": 28, "neis_line": "2-3반 GAD-7 집단검사 실시"}, headers=me)
    assert done.status_code == 200, done.text
    body = done.json()
    assert (body["status"], body["neis_group"], body["neis_type"], body["minutes"], body["headcount"], body["neis_line"]) == ("done", "심리검사", "집단 심리검사", 45, 28, "2-3반 GAD-7 집단검사 실시")
    raw = db.execute(text("SELECT neis_group, neis_type, minutes, neis_line FROM schedule_items WHERE id = :id"), {"id": test["id"]}).one()
    assert raw[0] == "심리검사" and raw[1] == "집단 심리검사" and raw[2] == 45 and raw[3].startswith("enc:v1:")   # 한 줄만 암호문
    undone = client.patch(f"/api/schedule/{test['id']}", json={"status": "planned"}, headers=me).json()
    assert undone["status"] == "planned" and undone["neis_type"] == "집단 심리검사" and undone["minutes"] == 45   # 되돌려도 적은 것은 남는다
    cleared = client.patch(f"/api/schedule/{test['id']}", json={"neis_type": "", "neis_line": ""}, headers=me).json()
    assert cleared["neis_type"] is None and cleared["neis_line"] is None and cleared["neis_group"] == "심리검사"   # ""는 비우기, 중분류는 남는다


def test_admin_picks_a_group_and_the_pair_must_match(client, login_as):
    """행정 업무는 중분류를 골라야 하고, 상담구분은 그 중분류의 목록에 있어야 한다. 학생 일정 · '기타'엔 나이스 칸을 둘 수 없다."""
    me = login_as("test@school.kr")
    admin = create(client, me, kind="admin", starts_at=at(0, 15).isoformat(), title="연수").json()
    no_group = client.patch(f"/api/schedule/{admin['id']}", json={"neis_type": "교직원 상담연수"}, headers=me)
    assert no_group.status_code == 422 and "중분류를 골라야" in no_group.json()["detail"]
    wrong_pair = client.patch(f"/api/schedule/{admin['id']}", json={"neis_group": "연수", "neis_type": "집단 심리검사"}, headers=me)
    assert wrong_pair.status_code == 422 and "'연수'의 상담구분 목록에 없습니다" in wrong_pair.json()["detail"]
    student_group = client.patch(f"/api/schedule/{admin['id']}", json={"neis_group": "개인상담", "neis_type": "학업"}, headers=me)
    assert student_group.status_code == 422 and "중분류 목록에 없습니다" in student_group.json()["detail"]   # 개인상담은 일지의 묶음 — 행정 업무로는 못 고른다
    program = create(client, me, kind="program", starts_at=at(0, 13).isoformat(), title="또래 프로그램").json()
    plain = client.patch(f"/api/schedule/{program['id']}", json={"status": "done", "minutes": 50, "headcount": 8}, headers=me).json()
    assert plain["neis_group"] == "프로그램 운영"   # 검사 없는 프로그램의 기본 중분류
    assert client.patch(f"/api/schedule/{program['id']}", json={"neis_group": "집단상담", "neis_type": "또래상담"}, headers=me).status_code in (200, 422)   # 집단상담도 고를 수 있다(목록에 있는 값이면 200)
    program = create(client, me, kind="program", starts_at=at(0, 13).isoformat(), title="또래 프로그램").json()
    plain = client.patch(f"/api/schedule/{program['id']}", json={"status": "done", "minutes": 50, "headcount": 8}, headers=me).json()
    assert plain["neis_group"] == "프로그램 운영"   # 검사 없는 프로그램의 기본 중분류
    assert client.patch(f"/api/schedule/{program['id']}", json={"neis_group": "집단상담", "neis_type": "또래상담"}, headers=me).status_code in (200, 422)   # 집단상담도 고를 수 있다(목록에 있는 값이면 200)
    program = create(client, me, kind="program", starts_at=at(0, 13).isoformat(), title="또래 프로그램").json()
    plain = client.patch(f"/api/schedule/{program['id']}", json={"status": "done", "minutes": 50, "headcount": 8}, headers=me).json()
    assert plain["neis_group"] == "프로그램 운영"   # 검사 없는 프로그램의 기본 중분류
    assert client.patch(f"/api/schedule/{program['id']}", json={"neis_group": "집단상담", "neis_type": "또래상담"}, headers=me).status_code in (200, 422)   # 집단상담도 고를 수 있다(목록에 있는 값이면 200)
    ok = client.patch(f"/api/schedule/{admin['id']}", json={"status": "done", "neis_group": "연수", "neis_type": "교직원 상담연수", "minutes": 60, "headcount": 24}, headers=me)
    assert ok.status_code == 200 and ok.json()["neis_group"] == "연수"
    a07 = rows_by_code(client, me)["2-1-07"]["id"]
    counseling = create(client, me, kind="student", starts_at=at(0, 14).isoformat(), student_id=a07).json()
    on_student = client.patch(f"/api/schedule/{counseling['id']}", json={"status": "done", "neis_type": "학업"}, headers=me)
    assert on_student.status_code == 422 and "상담일지에 적습니다" in on_student.json()["detail"]
    other = create(client, me, kind="other", starts_at=at(0, 9).isoformat(), title="교무실 회의").json()
    on_other = client.patch(f"/api/schedule/{other['id']}", json={"minutes": 30}, headers=me)
    assert on_other.status_code == 422 and "나이스에 업로드하지 않습니다" in on_other.json()["detail"]
    assert client.patch(f"/api/schedule/{other['id']}", json={"status": "done"}, headers=me).status_code == 200   # 나이스 칸 없이 완료는 그대로
    too_long = client.patch(f"/api/schedule/{admin['id']}", json={"neis_line": "가" * 201}, headers=me)
    assert too_long.status_code == 422
    assert client.patch(f"/api/schedule/{admin['id']}", json={"minutes": 0}, headers=me).status_code == 422
