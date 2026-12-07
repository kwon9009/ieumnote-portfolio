"""실적 내보내기 (F9-b): 나이스 줄 모으기 · 채울 줄 · 자동 문장 · 이름 검사 · 엑셀 파일과 상담제목 · '나이스에 올렸음'."""
from datetime import datetime, timedelta
from io import BytesIO

from openpyxl import load_workbook
from sqlalchemy import text

from app.core.clock import now_kst
from app.models import AuditLog
from app.services.exports import NEIS_COLUMNS, auto_line, names_in_line

FULL = {"kind": "student", "content": "회기", "method": "in_person", "minutes": 45, "neis_type": "학업"}


def case_of(client, headers, code):
    rows = client.get("/api/students", headers=headers).json()
    return next(row for row in rows if row["display_code"] == code)


def note(client, headers, case_id, held_at, **body):
    response = client.post(f"/api/cases/{case_id}/notes", json={**FULL, "held_at": held_at, **body}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def rows(client, headers, **params):
    response = client.get("/api/exports/neis", params=params, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def by_key(listing):
    return {row["key"]: row for row in listing["rows"]}


# ── 줄 모으기 ──────────────────────────────────────────
def test_rows_are_my_live_notes_and_done_schedules_only(client, login_as, db):
    """내 일지(살아 있는 것 · '기타' 빼고 · 접수 전 기록 포함)와 완료한 프로그램 · 행정 일정만 — 남의 일지 · 지운 일지 · 예정 일정 · 기타 일정은 없다. 일시순"""
    me = login_as("test@school.kr")
    a07 = case_of(client, me, "2-1-07")
    full = note(client, me, a07["latest_case"]["id"], "2026-09-01T14:00:00")
    other_kind = note(client, me, a07["latest_case"]["id"], "2026-09-02T14:00:00", kind="other", neis_type=None)
    gone = note(client, me, a07["latest_case"]["id"], "2026-09-03T14:00:00")
    assert client.delete(f"/api/notes/{gone['id']}", headers=me).status_code == 204
    c11 = case_of(client, me, "2-3-11")   # 케이스 없는 학생의 기록 한 줄 — 접수 전 기록도 나이스 줄
    quick = client.post(f"/api/students/{c11['id']}/notes", json={"held_at": "2026-09-04T10:00:00", "kind": "teacher", "content": "담임 상의", "minutes": 10, "neis_type": "정서발달"}, headers=me).json()
    done = client.post("/api/schedule", json={"kind": "admin", "starts_at": "2026-09-05T16:00:00", "title": "교직원 연수"}, headers=me).json()
    assert client.patch(f"/api/schedule/{done['id']}", json={"status": "done", "neis_group": "연수", "neis_type": "교직원 상담연수", "minutes": 60, "headcount": 24}, headers=me).status_code == 200
    planned = client.post("/api/schedule", json={"kind": "admin", "starts_at": "2026-09-06T16:00:00", "title": "예정 연수"}, headers=me).json()
    other = client.post("/api/schedule", json={"kind": "other", "starts_at": "2026-09-07T13:00:00", "title": "예방교육"}, headers=me).json()
    assert client.patch(f"/api/schedule/{other['id']}", json={"status": "done"}, headers=me).status_code == 200

    listing = rows(client, me, start="2026-09-01", end="2026-09-30")

    keys = [row["key"] for row in listing["rows"]]
    assert keys == [f"note:{full['id']}", f"note:{quick['id']}", f"schedule:{done['id']}"]
    assert f"note:{other_kind['id']}" not in keys and f"note:{gone['id']}" not in keys
    assert f"schedule:{planned['id']}" not in keys and f"schedule:{other['id']}" not in keys
    first, second, third = listing["rows"]
    assert (first["who"], first["student_label"], first["category"], first["group"], first["neis_type"], first["headcount"], first["grade"], first["method"]) == ("학생 본인", "강하루 2-1-07", "상담", "개인상담", "학업", 1, 2, "면담")
    assert (first["line"], first["auto"], first["issues"], first["title"], first["uploaded_at"]) == ("학업 관련 개인상담", True, [], None, None)
    assert (second["who"], second["group"], second["category"], second["case_id"], second["student_id"]) == ("교사", "교원 자문", "자문", None, c11["id"])
    assert (third["who"], third["student_label"], third["category"], third["group"], third["headcount"], third["grade"], third["line"]) == ("행정 업무", "교직원 연수", "교육", "연수", 24, None, "연수 - 교직원 상담연수")
    assert (listing["ready"], listing["fill"], listing["uploaded"]) == (3, 0, 0)
    assert rows(client, login_as("other@school.kr"), start="2026-09-01", end="2026-09-30")["rows"] == []   # 남의 줄은 없다


def test_fill_rows_name_their_missing_pieces_and_names(client, login_as):
    """채울 줄: 상담구분 · 걸린 시간이 비면 그 이름으로, 한 줄에 학생 코드 · 학년반 · 전교생 이름(성을 뺀 이름 + 조사)이 섞이면 '한 줄에 이름'. 적은 한 줄은 자동이 아니다"""
    me = login_as("test@school.kr")
    case_id = case_of(client, me, "2-1-07")["latest_case"]["id"]
    empty = note(client, me, case_id, "2026-09-01T14:00:00", minutes=None, neis_type=None)
    seat = note(client, me, case_id, "2026-09-02T14:00:00", neis_line="2-1-07 학생과 면담")
    other_name = note(client, me, case_id, "2026-09-03T14:00:00", neis_line="소율이 때문에 힘들다고 함")   # 다른 상담사 학생 이름(문소율) — 화면은 모른다
    clean = note(client, me, case_id, "2026-09-04T14:00:00", neis_line="학업 부담과 수면 문제를 다룸")
    group_less = client.post("/api/schedule", json={"kind": "program", "starts_at": "2026-09-05T11:00:00", "title": "또래 프로그램"}, headers=me).json()
    assert client.patch(f"/api/schedule/{group_less['id']}", json={"status": "done"}, headers=me).status_code == 200

    got = by_key(rows(client, me, start="2026-09-01", end="2026-09-30"))

    assert got[f"note:{empty['id']}"]["issues"] == ["상담구분", "걸린 시간"] and got[f"note:{empty['id']}"]["line"] is None
    assert got[f"note:{seat['id']}"]["issues"] == ["한 줄에 이름"]
    assert got[f"note:{other_name['id']}"]["issues"] == ["한 줄에 이름"]
    assert got[f"note:{clean['id']}"]["issues"] == [] and got[f"note:{clean['id']}"]["auto"] is False
    assert got[f"schedule:{group_less['id']}"]["issues"] == ["중분류", "상담구분", "걸린 시간"]   # 프로그램 운영은 완료 때 중분류가 없으면 인원도 묻지 않는다(중분류부터)


def test_auto_line_and_name_rules():
    assert auto_line("개인상담", "대인관계") == "대인관계 관련 개인상담"
    assert auto_line("교원 자문", "정서발달") == "정서발달 관련 교원 자문"
    assert auto_line("학부모상담", "학생관련상담") == "학부모상담 - 학생관련상담"
    names = ["강하루", "문소율", "김밝은"]
    assert names_in_line("하루가 늦게 옴", names) and names_in_line("강하루 면담", names) and names_in_line("2학년 1반 학생", names)
    assert not names_in_line("하루 종일 피곤하다고 함", names)   # 조사 없이 '하루'만 — 보통 말
    assert not names_in_line("2026-11-05 면담 예정", names)      # 날짜는 학생 코드가 아니다


# ── 파일과 상담제목 ──────────────────────────────────────
def test_file_has_16_official_columns_assigns_titles_once_and_skips_fill_rows(client, login_as, db):
    """엑셀은 가이드 p.129의 열 16개 · 올릴 줄만. 값도 예시 그대로(상담일자 숫자 8자리 · 학년 '2학년'). 상담제목은 '날짜_번호'로 매겨 저장되고 다시 받아도 같다. 같은 날 새 줄은 다음 번호. 접속기록 export_neis"""
    me = login_as("test@school.kr")
    case_id = case_of(client, me, "2-1-07")["latest_case"]["id"]
    first = note(client, me, case_id, "2026-09-01T14:00:00")
    second = note(client, me, case_id, "2026-09-01T16:00:00", kind="guardian", method="phone", minutes=20, neis_type="학생관련상담", neis_line="보호자와 통화")
    broken = note(client, me, case_id, "2026-09-02T14:00:00", minutes=None)

    assert client.put("/api/settings/me", json={"neis_category": "순회상담", "neis_affiliation": "전문상담사"}, headers=me).status_code == 200   # 값 셋은 설정에서 (F14-a)
    assert client.put("/api/settings/school", json={"wee": "Wee센터", "periods": ["09:00"]}, headers=me).status_code == 200
    response = client.post("/api/exports/neis/file", json={"start": "2026-09-01", "end": "2026-09-30"}, headers=me)

    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/vnd.openxmlformats") and 'filename="neis_2026-09-01_2026-09-30.xlsx"' in response.headers["content-disposition"]
    sheet = load_workbook(BytesIO(response.content)).active
    lines = [[cell.value for cell in row] for row in sheet.iter_rows()]
    assert lines[0] == NEIS_COLUMNS and len(lines) == 3   # 머리 + 올릴 줄 2 (시간 없는 줄은 빠진다)
    assert lines[1] == ["순회상담", "Wee센터", "상담", "개인상담", "학업", 1, 2026, 20260901, "2학년", None, "20260901_1", "학업 관련 개인상담", 0, 45, "전문상담사", "면담"]
    assert lines[2] == ["순회상담", "Wee센터", "상담", "학부모상담", "학생관련상담", 1, 2026, 20260901, "2학년", None, "20260901_2", "보호자와 통화", 0, 20, "전문상담사", "전화상담"]
    got = by_key(rows(client, me, start="2026-09-01", end="2026-09-30"))
    assert (got[f"note:{first['id']}"]["title"], got[f"note:{second['id']}"]["title"], got[f"note:{broken['id']}"]["title"]) == ("20260901_1", "20260901_2", None)
    again = load_workbook(BytesIO(client.post("/api/exports/neis/file", json={"start": "2026-09-01", "end": "2026-09-30"}, headers=me).content)).active
    assert [row[10].value for row in again.iter_rows(min_row=2)] == ["20260901_1", "20260901_2"]   # 다시 받아도 같은 번호
    third = note(client, me, case_id, "2026-09-01T10:00:00")   # 같은 날 더 이른 시각의 새 줄 — 매긴 번호는 그대로, 새 줄은 다음 번호
    client.post("/api/exports/neis/file", json={"start": "2026-09-01", "end": "2026-09-30"}, headers=me)
    got = by_key(rows(client, me, start="2026-09-01", end="2026-09-30"))
    assert (got[f"note:{third['id']}"]["title"], got[f"note:{first['id']}"]["title"]) == ("20260901_3", "20260901_1")
    actions = [row.action for row in db.query(AuditLog).filter(AuditLog.action == "export_neis")]
    assert len(actions) == 3


def test_file_with_nothing_ready_is_404_and_values_default(client, login_as):
    """값 셋을 저장한 적 없으면 가이드 p.129 예시의 기본값(F14-a: 설정에서 읽는다)"""
    me = login_as("test@school.kr")
    assert client.post("/api/exports/neis/file", json={"start": "2030-01-01", "end": "2030-01-31"}, headers=me).status_code == 404
    case_id = case_of(client, me, "2-1-07")["latest_case"]["id"]
    note(client, me, case_id, "2026-09-01T14:00:00")
    sheet = load_workbook(BytesIO(client.post("/api/exports/neis/file", json={"pending": True}, headers=me).content)).active
    first = [cell.value for cell in sheet[2]]
    assert (first[0], first[1], first[14]) == ("전문상담", "Wee클래스", "전문상담교사")   # 값 셋의 기본 — 가이드 p.129 예시
    assert client.post("/api/exports/neis/file", json={"start": "2026-09-30", "end": "2026-09-01"}, headers=me).status_code == 422


# ── '나이스에 올렸음' ──────────────────────────────────────
def test_mark_uploaded_hides_rows_from_pending_and_can_be_undone(client, login_as, db):
    """올렸음을 누르면 그 줄에 시각이 찍히고 '아직 안 올린 줄'에서 빠진다. 기간 보기엔 올린 날과 함께 남는다. 취소하면 돌아온다. 남의 줄 · 없는 줄은 건너뛴다. 접속기록 mark_neis"""
    me = login_as("test@school.kr")
    case_id = case_of(client, me, "2-1-07")["latest_case"]["id"]
    one = note(client, me, case_id, "2026-09-01T14:00:00")
    two = note(client, me, case_id, "2026-09-02T14:00:00")
    done = client.post("/api/schedule", json={"kind": "admin", "starts_at": "2026-09-05T16:00:00", "title": "연수"}, headers=me).json()
    client.patch(f"/api/schedule/{done['id']}", json={"status": "done", "neis_group": "연수", "neis_type": "교직원 상담연수", "minutes": 60, "headcount": 24}, headers=me)
    other = login_as("other@school.kr")
    theirs = client.post(f"/api/cases/{case_of(client, other, '1-1-02')['latest_case']['id']}/notes", json={**FULL, "held_at": "2026-09-01T14:00:00"}, headers=other).json()

    marked = client.post("/api/exports/neis/uploaded", json={"keys": [f"note:{one['id']}", f"schedule:{done['id']}", f"note:{theirs['id']}", "note:999999"]}, headers=me)

    assert marked.status_code == 200 and marked.json() == {"updated": 2}
    pending = by_key(rows(client, me))
    assert f"note:{one['id']}" not in pending and f"schedule:{done['id']}" not in pending and f"note:{two['id']}" in pending
    month = rows(client, me, start="2026-09-01", end="2026-09-30", pending=False)
    assert (month["ready"], month["uploaded"]) == (3, 2) and by_key(month)[f"note:{one['id']}"]["uploaded_at"] is not None
    assert by_key(rows(client, other))[f"note:{theirs['id']}"]["uploaded_at"] is None   # 남의 줄은 그대로
    assert client.post("/api/exports/neis/uploaded", json={"keys": [f"note:{one['id']}"], "uploaded": False}, headers=me).json() == {"updated": 1}
    assert f"note:{one['id']}" in by_key(rows(client, me))
    assert client.post("/api/exports/neis/uploaded", json={"keys": ["note:abc"]}, headers=me).status_code == 422
    details = [row.detail for row in db.query(AuditLog).filter(AuditLog.action == "mark_neis").order_by(AuditLog.id)]
    assert details == ["올림 2줄", "취소 1줄"]
    assert db.execute(text("SELECT neis_uploaded_at FROM session_notes WHERE id = :id"), {"id": one["id"]}).scalar() is None


def test_schedule_headcount_rules(client, login_as):
    """집단 · 연수는 인원이 없으면 채울 줄(시간도), 자기 계발 같은 것은 인원 1"""
    me = login_as("test@school.kr")
    long = client.post("/api/schedule", json={"kind": "admin", "starts_at": "2026-09-05T16:00:00", "title": "연수"}, headers=me).json()
    client.patch(f"/api/schedule/{long['id']}", json={"status": "done", "neis_group": "연수", "neis_type": "교직원 상담연수"}, headers=me)
    own = client.post("/api/schedule", json={"kind": "admin", "starts_at": "2026-09-06T16:00:00", "title": "연수 참석"}, headers=me).json()
    client.patch(f"/api/schedule/{own['id']}", json={"status": "done", "neis_group": "자기 계발", "neis_type": "상담연수참석", "minutes": 120}, headers=me)

    got = by_key(rows(client, me, start="2026-09-01", end="2026-09-30"))

    assert (got[f"schedule:{long['id']}"]["minutes"], got[f"schedule:{long['id']}"]["issues"]) == (None, ["걸린 시간", "상담인원"])
    assert (got[f"schedule:{own['id']}"]["headcount"], got[f"schedule:{own['id']}"]["issues"], got[f"schedule:{own['id']}"]["category"]) == (1, [], "연구")


def test_exports_require_login(client):
    assert client.get("/api/exports/neis").status_code == 401
    assert client.post("/api/exports/neis/file", json={}).status_code == 401
    assert client.post("/api/exports/neis/uploaded", json={"keys": ["note:1"]}).status_code == 401
