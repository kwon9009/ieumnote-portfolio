from datetime import timedelta
from io import BytesIO

import pytest
from openpyxl import load_workbook

from app.core.clock import now_kst
from app.models import AuditLog
from app.services.builtin_assessments import sync_builtin_assessments

ME, OTHER = "test@school.kr", "other@school.kr"
NOTE = {"kind": "student", "content": "회기", "method": "in_person", "minutes": 45, "neis_type": "학업"}


@pytest.fixture(autouse=True)
def builtin_assessments(db):
    sync_builtin_assessments(db)
    db.commit()


def student_of(client, headers, code):
    return next(row for row in client.get("/api/students", headers=headers).json() if row["display_code"] == code)


def finished_run(client, headers, student_id, assessment_id, values, mode="onscreen", administered_on=None):
    """실시를 만들어 모두 답하고 제출한다."""
    body = {"student_id": student_id, "assessment_id": assessment_id, "mode": mode}
    if administered_on is not None:
        body["administered_on"] = administered_on
    made = client.post("/api/runs", json=body, headers=headers)
    assert made.status_code == 201, made.text
    run_id = made.json()["id"]
    for no, value in enumerate(values, start=1):
        assert client.put(f"/api/runs/{run_id}/answers/{no}", json={"value": value}, headers=headers).status_code == 204
    assert client.post(f"/api/runs/{run_id}/submit", headers=headers).status_code == 204
    return run_id


def note(client, headers, case_id, held_at, **changes):
    response = client.post(f"/api/cases/{case_id}/notes", json={**NOTE, "held_at": held_at, **changes}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def actions(db, action):
    return [row.detail for row in db.query(AuditLog).filter(AuditLog.action == action).order_by(AuditLog.id)]


def test_results_are_my_finished_runs_in_the_period(client, login_as, db):
    me, other = login_as(ME), login_as(OTHER)
    haru = student_of(client, me, "2-1-07")
    today = now_kst().date()
    crisis = finished_run(client, me, haru["id"], "phq_a", [2, 2, 2, 2, 2, 1, 1, 2, 1])
    paper = finished_run(
        client, me, haru["id"], "gad_7", [1, 1, 0, 0, 0, 0, 0], mode="paper", administered_on="2026-09-15"
    )
    pending = client.post(
        "/api/runs", json={"student_id": haru["id"], "assessment_id": "gad_7", "mode": "onscreen"}, headers=me
    )
    assert pending.status_code == 201, pending.text
    soyul = student_of(client, other, "1-1-02")
    finished_run(client, other, soyul["id"], "gad_7", [0] * 7)

    got = client.get(
        "/api/exports/results", params={"start": str(today - timedelta(days=1)), "end": str(today)}, headers=me
    )
    assert got.status_code == 200, got.text
    body = got.json()
    detail = client.get(f"/api/runs/{crisis}", headers=me).json()
    assert body["unfinished"] == 1
    assert body["title"].endswith(" 검사 결과")
    assert [
        (
            r["no"],
            r["run_id"],
            r["administered_on"],
            r["seat"],
            r["student_name"],
            r["assessment_name"],
            r["mode"],
            r["total_score"],
            r["prorated"],
            r["band_label"],
            r["crisis"],
        )
        for r in body["rows"]
    ] == [
        (
            1,
            crisis,
            str(today),
            "2-1-07",
            "강하루",
            "PHQ-A",
            "화면",
            detail["total_score"],
            False,
            detail["band_label"],
            True,
        )
    ]

    september = client.get(
        "/api/exports/results", params={"start": "2026-09-01", "end": "2026-09-30"}, headers=me
    ).json()
    assert september["unfinished"] == 0
    assert september["title"] == "2026년 9월 검사 결과"
    assert [
        (r["run_id"], r["administered_on"], r["assessment_name"], r["mode"], r["total_score"], r["crisis"])
        for r in september["rows"]
    ] == [(paper, "2026-09-15", "GAD-7", "종이", 2, False)]
    assert (
        client.get("/api/exports/results", params={"start": "2026-10-01", "end": "2026-10-31"}, headers=me).json()[
            "rows"
        ]
        == []
    )
    assert (
        client.get("/api/exports/results", params={"start": "2026-09-02", "end": "2026-09-01"}, headers=me).status_code
        == 422
    )
    assert actions(db, "view_results") == [
        f"{today - timedelta(days=1)}~{today} 1줄",
        "2026-09-01~2026-09-30 1줄",
        "2026-10-01~2026-10-31 0줄",
    ]


def test_results_file_has_the_columns_and_hides_names(client, login_as, db):
    me = login_as(ME)
    haru = student_of(client, me, "2-1-07")
    finished_run(
        client, me, haru["id"], "phq_a", [2, 2, 2, 2, 2, 1, 1, 2, 1], mode="paper", administered_on="2026-09-16"
    )
    finished_run(client, me, haru["id"], "gad_7", [1, 1, 0, 0, 0, 0, 0], mode="paper", administered_on="2026-09-15")

    response = client.post("/api/exports/results/file", json={"start": "2026-09-01", "end": "2026-09-30"}, headers=me)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert 'filename="results_2026-09-01_2026-09-30.xlsx"' in response.headers["content-disposition"]
    sheet = load_workbook(BytesIO(response.content)).active
    assert sheet["A1"].value == "2026년 9월 검사 결과"
    assert [cell.value for cell in sheet[3]] == [
        "연번",
        "실시일",
        "학년",
        "반",
        "번호",
        "이름",
        "검사",
        "방식",
        "총점",
        "수준",
        "위기 응답",
    ]
    rows = [[cell.value for cell in row] for row in sheet.iter_rows(min_row=4)]
    assert [row[:9] + [row[10]] for row in rows] == [
        [1, "2026-09-15", 2, 1, 7, "강하루", "GAD-7", "종이", 2, None],
        [2, "2026-09-16", 2, 1, 7, "강하루", "PHQ-A", "종이", 15, "있음"],
    ]

    hidden = client.post(
        "/api/exports/results/file", json={"start": "2026-09-01", "end": "2026-09-30", "hide_names": True}, headers=me
    )
    sheet = load_workbook(BytesIO(hidden.content)).active
    assert [row[5].value for row in sheet.iter_rows(min_row=4)] == [None, None]
    empty = client.post("/api/exports/results/file", json={"start": "2026-10-01", "end": "2026-10-31"}, headers=me)
    assert empty.status_code == 200
    assert load_workbook(BytesIO(empty.content)).active.max_row == 3
    assert actions(db, "export_results") == [
        "2026-09-01~2026-09-30 2줄",
        "2026-09-01~2026-09-30 2줄 이름 가림",
        "2026-10-01~2026-10-31 0줄",
    ]


def test_summary_counts_by_neis_classification_sessions_tests_and_external(client, login_as, db):
    me = login_as(ME)
    haru = student_of(client, me, "2-1-07")
    case_id = haru["latest_case"]["id"]
    note(client, me, case_id, "2026-09-01T14:00:00")
    note(client, me, case_id, "2026-09-02T14:00:00", neis_type="진로", minutes=30)
    note(
        client,
        me,
        case_id,
        "2026-09-03T14:00:00",
        kind="guardian",
        neis_type="학생관련상담",
        method="phone",
        minutes=20,
    )
    note(client, me, case_id, "2026-09-04T14:00:00", neis_type=None, minutes=None)
    done = client.post(
        "/api/schedule", json={"kind": "admin", "starts_at": "2026-09-06T16:00:00", "title": "연수 참석"}, headers=me
    ).json()
    assert (
        client.patch(
            f"/api/schedule/{done['id']}",
            json={"status": "done", "neis_group": "자기 계발", "neis_type": "상담연수참석", "minutes": 120},
            headers=me,
        ).status_code
        == 200
    )
    finished_run(client, me, haru["id"], "gad_7", [1, 1, 0, 0, 0, 0, 0], mode="paper", administered_on="2026-09-15")
    finished_run(
        client, me, haru["id"], "phq_a", [2, 2, 2, 2, 2, 1, 1, 2, 1], mode="paper", administered_on="2026-09-16"
    )
    external = client.post(
        f"/api/students/{haru['id']}/external-results",
        json={
            "test_name": "MMPI-A",
            "administered_on": "2026-09-20",
            "agency": "Wee센터",
            "scores": [{"scale": "D", "value": "71"}],
            "summary": "요약",
        },
        headers=me,
    )
    assert external.status_code == 201, external.text

    got = client.get("/api/exports/summary", params={"start": "2026-09-01", "end": "2026-09-30"}, headers=me)
    assert got.status_code == 200, got.text
    body = got.json()
    assert body["title"] == "2026년 9월 실적 집계"
    assert [
        (line["category"], line["group"], line["neis_type"], line["count"], line["headcount"], line["minutes"])
        for line in body["lines"]
    ] == [
        ("상담", "학부모상담", "학생관련상담", 1, 1, 20),
        ("상담", "개인상담", "학업", 1, 1, 45),
        ("상담", "개인상담", "진로", 1, 1, 30),
        ("연구", "자기 계발", "상담연수참석", 1, 1, 120),
        (None, None, None, 1, 1, 0),
    ]
    assert body["total"] == {
        "category": "합계",
        "group": None,
        "neis_type": None,
        "count": 5,
        "headcount": 5,
        "minutes": 215,
    }
    assert (body["student_sessions"], body["guardian_sessions"], body["students"], body["uploaded"], body["fill"]) == (
        3,
        1,
        1,
        0,
        1,
    )
    assert body["assessments"] == [
        {"name": "GAD-7", "count": 1, "crisis": 0},
        {"name": "PHQ-A", "count": 1, "crisis": 1},
    ]
    assert body["external"] == 1
    empty = client.get("/api/exports/summary", params={"start": "2026-10-01", "end": "2026-10-31"}, headers=me).json()
    assert empty["lines"] == []
    assert empty["total"]["count"] == 0
    assert empty["assessments"] == []
    assert empty["external"] == 0

    response = client.post("/api/exports/summary/file", json={"start": "2026-09-01", "end": "2026-09-30"}, headers=me)
    assert response.status_code == 200
    assert 'filename="summary_2026-09-01_2026-09-30.xlsx"' in response.headers["content-disposition"]
    sheet = load_workbook(BytesIO(response.content)).active
    rows = [[cell.value for cell in row] for row in sheet.iter_rows()]
    assert rows[0][0] == "2026년 9월 실적 집계"
    assert rows[2] == [
        "대분류",
        "중분류",
        "상담구분",
        "건수",
        "인원",
        "시간(분)",
    ]
    assert rows[3] == ["상담", "학부모상담", "학생관련상담", 1, 1, 20]
    assert rows[7] == ["분류 없음", None, None, 1, 1, 0]
    assert rows[8] == ["합계", None, None, 5, 5, 215]
    assert rows[10][:2] == ["학생 상담", 3]
    assert rows[11][:2] == ["보호자 상담", 1]
    assert rows[12][:2] == ["상담한 학생", 1]
    assert rows[16][:3] == ["GAD-7", 1, 0]
    assert rows[17][:3] == ["PHQ-A", 1, 1]
    assert rows[18][:2] == ["외부 검사 결과", 1]
    assert actions(db, "export_summary") == ["2026-09-01~2026-09-30"]
    assert actions(db, "view_summary") == []


def test_results_and_summary_require_login(client):
    assert client.get("/api/exports/results", params={"start": "2026-09-01", "end": "2026-09-30"}).status_code == 401
    assert (
        client.post("/api/exports/results/file", json={"start": "2026-09-01", "end": "2026-09-30"}).status_code == 401
    )
    assert client.get("/api/exports/summary", params={"start": "2026-09-01", "end": "2026-09-30"}).status_code == 401
    assert (
        client.post("/api/exports/summary/file", json={"start": "2026-09-01", "end": "2026-09-30"}).status_code == 401
    )
