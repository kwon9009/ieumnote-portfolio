from datetime import timedelta

import pytest

from app.core import config
from app.models import AuditLog, Transcript
from app.services import assistant, llm

ME, OTHER = "test@school.kr", "other@school.kr"
NOTE = {"kind": "student", "content": "회기", "method": "in_person", "minutes": 45, "neis_type": "학업"}
DRAFT_TEXT = """상세 일지:
학생이 새벽에 자주 깬다고 말했다. 개학을 앞두고 걱정이 늘었다고 했다.
보호자에게는 말하지 않았다고 했다.
다음 계획:
수면 일지 확인
간결 일지:
수면과 개학 불안 관련 개인상담"""
SUMMARY_TEXT = """주요 호소:
새벽에 깨는 일이 잦고 개학이 걱정된다고 했다.
회기 흐름:
수면 이야기에서 보호자 이야기로 이어졌다.
상담사 반응:
반영과 개방 질문을 썼다.
다음 회기에 볼 것:
보호자에게 말하지 못한 까닭."""


class FakeAdapter:
    def __init__(self):
        self.calls = []
        self.reply = DRAFT_TEXT
        self.fail = None
        self.names = [config.LLM_MODEL]

    def models(self):
        return self.names

    def complete(self, system, user, *, max_tokens=900, temperature=0.3):
        self.calls.append((system, user))
        if self.fail is not None:
            raise self.fail
        if "한 구간입니다" in system:
            return "구간 정리 문장."
        return self.reply


@pytest.fixture
def ai(monkeypatch):
    fake = FakeAdapter()
    monkeypatch.setattr(llm, "ADAPTER", fake)
    return fake


def student_of(client, headers, code):
    return next(row for row in client.get("/api/students", headers=headers).json() if row["display_code"] == code)


def case_of(client, headers):
    """일지가 없는 내 학생의 케이스."""
    for student in client.get("/api/students", headers=headers).json():
        if len(student["name"]) < 3:
            continue
        latest = student["latest_case"]
        if latest is None or latest.get("status") == "closed":
            created = client.post(f"/api/students/{student['id']}/cases", json={"summary": None}, headers=headers)
            assert created.status_code == 201, created.text
            return created.json(), student
        detail = client.get(f"/api/cases/{latest['id']}", headers=headers).json()
        if not detail["notes"]:
            return detail, student
    raise AssertionError("일지 없는 케이스가 없다")


def note_of(client, headers, case_id, days=1, **changes):
    from app.core.clock import now_kst

    response = client.post(
        f"/api/cases/{case_id}/notes",
        json={**NOTE, "held_at": (now_kst() - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M"), **changes},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def actions(db, action):
    return [row.detail for row in db.query(AuditLog).filter(AuditLog.action == action).order_by(AuditLog.id)]


def test_tier_label_names_bundled_models_only():
    assert (
        llm.tier_label("ieumnote-light"),
        llm.tier_label("ieumnote-balanced"),
        llm.tier_label("ieumnote-strong"),
    ) == ("경량", "균형", "고성능")
    assert (llm.tier_label("qwen3:4b-instruct"), llm.tier_label(""), llm.tier_label("ieumnote-unknown")) == (
        None,
        None,
        None,
    )


def test_status_reflects_server_and_model(client, login_as, ai):
    headers = login_as(ME)
    assert client.get("/api/assistant/status", headers=headers).json() == {
        "available": True,
        "model": config.LLM_MODEL,
        "reason": None,
        "label": None,
    }
    ai.names = ["gemma3:4b"]
    body = client.get("/api/assistant/status", headers=headers).json()
    assert body["available"] is False
    assert "ollama pull" in body["reason"]
    ai.names = []
    assert client.get("/api/assistant/status", headers=headers).json()["available"] is True
    assert client.get("/api/assistant/status").status_code == 401


def test_draft_needs_memo_and_sends_seat_not_name(client, login_as, ai, db):
    headers = login_as(ME)
    case, student = case_of(client, headers)
    short = client.post(
        "/api/assistant/draft", json={"case_id": case["id"], "memo": "짧음", "kind": "student"}, headers=headers
    )
    assert short.status_code == 422
    assert "메모" in short.json()["detail"]
    assert ai.calls == []
    name, given = student["name"], student["name"][1:]
    note_of(
        client,
        headers,
        case["id"],
        days=20,
        content=f"라포 형성 단계. {name}이 약속한 시간에 스스로 찾아왔다.",
        next_plan="수면 확인",
    )
    response = client.post(
        "/api/assistant/draft",
        json={
            "case_id": case["id"],
            "memo": f"{given}야 잠은 어땠니 물음. {name} 새벽에 자주 깬다고 함. 개학 걱정.",
            "kind": "student",
            "neis_type": "학업",
        },
        headers=headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["content"].startswith("학생이 새벽에")
    assert body["neis_line"] == "수면과 개학 불안 관련 개인상담"
    assert "next_plan" not in body
    assert body["sources"] == ["이번 회기 메모"]
    assert body["warnings"] == []
    assert body["model"] == config.LLM_MODEL
    system, user = ai.calls[-1]
    assert student["name"] not in user
    assert student["name"] not in system
    assert given + "야" not in user
    assert f"학생: {student['display_code']}" in user
    assert "2회기" in user
    assert "상담구분: 학업" in user
    assert "학생 새벽에 자주 깬다고 함" in user
    assert "학생 잠은 어땠니" in user
    assert "지난 회기 기록" not in user
    assert "약속한 시간에" not in user
    assert "학생이 말한 것은" in system
    assert "예시 메모" in system
    assert "진단명" in system
    assert "이름은 쓰지 않" in system
    detail = actions(db, "ai_draft")
    assert len(detail) == 1
    assert detail[0].startswith("note new memo ")
    assert detail[0].endswith(f"자 {config.LLM_MODEL} 0.0s")
    by_student = client.post(
        "/api/assistant/draft",
        json={"student_id": student["id"], "memo": "일정 양식에서 학생으로 가리킨 메모", "kind": "student"},
        headers=headers,
    )
    assert by_student.status_code == 200
    assert by_student.json()["sources"] == ["이번 회기 메모"]
    assert ", 2회기" in ai.calls[-1][1]


def test_draft_with_note_uses_confirmed_transcript_only(client, login_as, ai, db):
    headers = login_as(ME)
    case, student = case_of(client, headers)
    note = note_of(client, headers, case["id"], days=2)
    other = note_of(client, headers, case["id"], days=3)
    transcript = Transcript(
        note_id=note["id"],
        counselor_id=1,
        source="typed",
        status="done",
        progress=100,
        segments=[
            {
                "no": 1,
                "start": None,
                "end": None,
                "speaker": "student",
                "text": f"{student['name']}는 새벽에 깨요",
                "flag": False,
                "done": False,
            }
        ],
    )
    db.add(transcript)
    db.commit()
    without_memo = client.post(
        "/api/assistant/draft", json={"case_id": case["id"], "memo": "", "note_id": note["id"]}, headers=headers
    )
    assert without_memo.status_code == 422
    transcript.status = "confirmed"
    db.commit()
    response = client.post(
        "/api/assistant/draft", json={"case_id": case["id"], "memo": "", "note_id": note["id"]}, headers=headers
    )
    assert response.status_code == 200, response.text
    assert response.json()["sources"] == ["확정한 축어록 1줄"]
    _, user = ai.calls[-1]
    assert "이번 회기 축어록(확정):\n학생: 학생은 새벽에 깨요" in user
    assert student["name"] not in user
    assert ", 2회기" in user
    assert "(1회기)" not in user
    assert (
        client.post(
            "/api/assistant/draft", json={"memo": "", "note_id": other["id"] + 1000}, headers=headers
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/assistant/draft", json={"memo": "", "note_id": note["id"]}, headers=login_as(OTHER)
        ).status_code
        == 404
    )
    assert (
        client.post("/api/assistant/draft", json={"memo": "메모를 열 글자 넘게 적었다"}, headers=headers).status_code
        == 422
    )
    assert actions(db, "ai_draft")[-1].startswith(f"note {note['id']} memo 0자")


def test_draft_warns_on_diagnosis_words_and_parses_loose_output(client, login_as, ai):
    headers = login_as(ME)
    case, _ = case_of(client, headers)
    ai.reply = "**상세 일지**: 학생이 우울증 같다고 했다.\n다음 계획 : ADHD 검사 의뢰\n간결 일지: 학업 관련 개인상담"
    body = client.post(
        "/api/assistant/draft", json={"case_id": case["id"], "memo": "메모를 열 글자 넘게 적었다"}, headers=headers
    ).json()
    assert body["content"] == "학생이 우울증 같다고 했다."
    assert body["neis_line"] == "학업 관련 개인상담"
    assert body["warnings"] == ["진단 표현이 섞여 있습니다. 관찰한 행동과 학생의 말로 수정해 주세요: 우울증"]
    ai.reply = "<think>생각</think>\n표제 없이 그냥 쓴 글이다."
    body = client.post(
        "/api/assistant/draft", json={"case_id": case["id"], "memo": "메모를 열 글자 넘게 적었다"}, headers=headers
    ).json()
    assert body["content"].endswith("그냥 쓴 글이다.")
    assert body["neis_line"] == ""


def test_summary_needs_confirmed_transcript_and_mine(client, login_as, ai, db):
    headers = login_as(ME)
    case, student = case_of(client, headers)
    note = note_of(client, headers, case["id"])
    transcript = Transcript(
        note_id=note["id"],
        counselor_id=1,
        source="typed",
        status="done",
        progress=100,
        segments=[
            {
                "no": 1,
                "start": None,
                "end": None,
                "speaker": "counselor",
                "text": f"{student['name'][1:]}야 잠은 어땠어?",
                "flag": False,
                "done": True,
            },
            {
                "no": 2,
                "start": None,
                "end": None,
                "speaker": "student",
                "text": "새벽에 깨요.",
                "flag": False,
                "done": True,
            },
        ],
    )
    db.add(transcript)
    db.commit()
    assert client.post(f"/api/transcripts/{transcript.id}/summary", headers=headers).status_code == 409
    transcript.status = "confirmed"
    db.commit()
    ai.reply = SUMMARY_TEXT
    response = client.post(f"/api/transcripts/{transcript.id}/summary", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["summary"].startswith("주요 호소:")
    assert body["sources"] == ["확정한 축어록 2줄"]
    assert body["warnings"] == []
    _, user = ai.calls[-1]
    assert "상담사: 학생 잠은 어땠어?\n학생: 새벽에 깨요." in user
    assert student["name"] not in user
    assert "1회기" in user
    assert client.post(f"/api/transcripts/{transcript.id}/summary", headers=login_as(OTHER)).status_code == 404
    assert actions(db, "ai_summary") == [f"2줄 {config.LLM_MODEL} 0.0s"]


def test_long_transcript_is_summarized_in_chunks(client, login_as, ai, db):
    headers = login_as(ME)
    case, student = case_of(client, headers)
    note = note_of(client, headers, case["id"])
    rows = [
        {
            "no": i + 1,
            "start": None,
            "end": None,
            "speaker": "student" if i % 2 else "counselor",
            "text": f"{i + 1}번째 발화 " + "말" * 100,
            "flag": False,
            "done": True,
        }
        for i in range(60)
    ]
    transcript = Transcript(
        note_id=note["id"], counselor_id=1, source="typed", status="confirmed", progress=100, segments=rows
    )
    db.add(transcript)
    db.commit()
    ai.reply = SUMMARY_TEXT
    body = client.post(f"/api/transcripts/{transcript.id}/summary", headers=headers).json()
    assert body["sources"] == ["확정한 축어록 60줄(3구간으로 나눠 요약)"]
    assert body["summary"].startswith("주요 호소:")
    assert len(ai.calls) == 4
    assert all("한 구간입니다" in system for system, _ in ai.calls[:3])
    assert "구간 1/3" in ai.calls[0][1]
    assert "구간 3/3" in ai.calls[2][1]
    final_system, final_user = ai.calls[3]
    assert "축어록 구간 정리(순서대로):" in final_user
    assert "구간 1: 구간 정리 문장." in final_user
    assert "구간 3: 구간 정리 문장." in final_user
    assert "60번째 발화" not in final_user
    assert not llm._lock.locked()
    ai.calls.clear()
    ai.reply = DRAFT_TEXT
    drafted = client.post("/api/assistant/draft", json={"memo": "", "note_id": note["id"]}, headers=headers).json()
    assert drafted["sources"] == ["확정한 축어록 60줄(3구간으로 나눠 정리)"]
    assert len(ai.calls) == 4
    assert "이번 회기 축어록 구간 정리(순서대로)(확정):" in ai.calls[3][1]


def test_engine_missing_busy_and_failure(client, login_as, ai, monkeypatch):
    headers = login_as(ME)
    case, _ = case_of(client, headers)
    body = {"memo": "메모를 열 글자 넘게 적었다"}
    ai.names = ["other:1b"]
    missing = client.post("/api/assistant/draft", json={"case_id": case["id"], **body}, headers=headers)
    assert missing.status_code == 503
    assert "ollama pull" in missing.json()["detail"]
    ai.names = [config.LLM_MODEL]
    assert llm._lock.acquire(blocking=False)
    try:
        busy = client.post("/api/assistant/draft", json={"case_id": case["id"], **body}, headers=headers)
    finally:
        llm._lock.release()
    assert busy.status_code == 409
    assert "다른 AI 작업" in busy.json()["detail"]
    ai.fail = TimeoutError()
    down = client.post("/api/assistant/draft", json={"case_id": case["id"], **body}, headers=headers)
    assert down.status_code == 502
    assert "응답하지 않습니다" in down.json()["detail"]
    ai.fail = None
    ai.reply = ""
    empty = client.post("/api/assistant/draft", json={"case_id": case["id"], **body}, headers=headers)
    assert empty.status_code == 502
    assert "빈 답" in empty.json()["detail"]
    assert not llm._lock.locked()


def test_mask_names_parse_and_url_policy():
    masked = assistant.mask_names(
        "강하루가 왔다. 하루야 잘 지냈니. 하루는 하루 종일 잤다. 김보호 어머니와 통화.", "강하루", ["김보호"]
    )
    assert masked == "학생이 왔다. 학생 잘 지냈니. 학생은 하루 종일 잤다. 보호자 어머니와 통화."
    assert assistant.mask_names("이름 없음", None) == "이름 없음"
    assert assistant.mask_names("김민", "김민") == "학생"
    assert assistant.diagnosis_words("우울증과 ADHD, 진단 아님") == ["우울증", "ADHD", "진단"]
    assert assistant.diagnosis_words("우울증상이 있음. 강박증상도 보임") == []
    assert assistant.diagnosis_words("우울증 상이 있음. 강박증이 의심됨. 틱 장애") == ["우울증", "강박증", "틱장애"]
    line = "상담사: " + "가" * 1000
    assert assistant.split_chunks([line] * 4) == ["\n".join([line] * 4)]
    assert assistant.split_chunks([line] * 6) == ["\n".join([line] * 2)] * 3
    assert assistant.split_chunks(["학생: 네"]) == ["학생: 네"]
    parsed = assistant.parse_draft("상세 일지:\n첫 문장.\n둘째 문장.\n다음 계획:\n계획\n간결 일지:\n한 줄")
    assert parsed == {"content": "첫 문장. 둘째 문장.", "neis_line": "한 줄"}
    assert (
        assistant.parse_draft("상세 일지:\n첫 문단.\n\n둘째 문단.\n간결 일지:\n줄")["content"] == "첫 문단.\n둘째 문단."
    )
    assert llm.model_listed("qwen3", ["qwen3:latest"])
    assert not llm.model_listed("qwen3:4b-instruct", ["qwen3:latest", "qwen3:4b"])
    for ok in (
        "http://127.0.0.1:11434/v1",
        "http://localhost:11434/v1",
        "http://172.16.42.84:8000/v1",
        "http://192.168.0.10/v1",
        "http://10.1.2.3:11434/v1",
    ):
        config.check_local_url(ok)
    for bad in (
        "https://api.openai.com/v1",
        "http://8.8.8.8/v1",
        "http://ollama.example.com/v1",
        "ftp://127.0.0.1/v1",
        "127.0.0.1:11434",
    ):
        with pytest.raises(RuntimeError):
            config.check_local_url(bad)
