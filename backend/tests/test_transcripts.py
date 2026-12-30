import queue
import subprocess
import sys
from datetime import timedelta
from io import BytesIO
from pathlib import Path

import pytest

from app.core import audio_store
from app.core.clock import now_kst
from app.core.crypto import DecryptError
from app.models import AuditLog, Transcript
from app.services import stt

ME, OTHER = "test@school.kr", "other@school.kr"
NOTE = {"kind": "student", "content": "회기", "method": "in_person", "minutes": 45, "neis_type": "학업"}
FAKE_ROWS = [
    {
        "no": 1,
        "start": 0.0,
        "end": 3.2,
        "speaker": None,
        "text": "지난주에 잠은 좀 어땠어?",
        "flag": False,
        "done": False,
    },
    {"no": 2, "start": 3.5, "end": 8.0, "speaker": None, "text": "그냥 새벽에 자주 깨요.", "flag": True, "done": False},
    {
        "no": 3,
        "start": 8.4,
        "end": 12.0,
        "speaker": None,
        "text": "새벽에 깨고 개학 생각을 하면 더 걱정이 되는구나.",
        "flag": False,
        "done": False,
    },
]


class FakeEngine:
    """정해진 발화를 돌려주는 가짜 음성 인식 엔진."""

    def __init__(self):
        self.calls = []
        self.fail = None

    def transcribe(self, audio, on_progress):
        self.calls.append(audio)
        if self.fail is not None:
            raise self.fail
        on_progress(50)
        return [dict(row) for row in FAKE_ROWS], 39.1


@pytest.fixture
def engine(monkeypatch, tmp_path):
    """변환을 요청 안에서 바로 실행하고, 음성은 임시 폴더에 둔다."""
    fake = FakeEngine()
    monkeypatch.setattr(stt, "ENGINE", fake)
    monkeypatch.setattr(stt, "INLINE", True)
    monkeypatch.setattr(stt, "status", lambda: {"available": True, "model": "fake", "reason": None})
    monkeypatch.setattr(audio_store, "AUDIO_DIR", tmp_path / "audio")
    monkeypatch.setattr(stt, "_queue", queue.Queue())
    return fake


def student_of(client, headers, code):
    return next(row for row in client.get("/api/students", headers=headers).json() if row["display_code"] == code)


def note_of(client, headers, case_id, **changes):
    response = client.post(
        f"/api/cases/{case_id}/notes",
        json={**NOTE, "held_at": (now_kst() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"), **changes},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def consent(client, headers, student_id, day="2026-08-07"):
    response = client.patch(
        f"/api/students/{student_id}",
        json={"recording_consent_at": day, "recording_consent_note": "수퍼비전용, 학년도 말까지"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    return response.json()


def upload(client, headers, note_id, name="5회기.m4a", data=b"fake-audio-bytes"):
    return client.post(
        f"/api/notes/{note_id}/transcript", files={"file": (name, BytesIO(data), "audio/mp4")}, headers=headers
    )


def actions(db, action):
    return [row.detail for row in db.query(AuditLog).filter(AuditLog.action == action).order_by(AuditLog.id)]


def test_recording_consent_lives_in_student_info_and_gates_upload(client, login_as, engine):
    me = login_as(ME)
    student = student_of(client, me, "2-1-07")
    case_id = student["latest_case"]["id"]
    note = note_of(client, me, case_id)
    page = client.get(f"/api/notes/{note['id']}/transcript", headers=me).json()
    assert page["transcript"] is None
    assert page["recording_consent_at"] is None
    assert page["engine"]["available"] is True
    assert page["session"] >= 1
    assert page["student"]["display_code"] == "2-1-07"
    assert page["note"]["id"] == note["id"]
    refused = upload(client, me, note["id"])
    assert refused.status_code == 422
    assert "녹음 동의일" in refused.json()["detail"]
    detail = consent(client, me, student["id"])
    assert detail["recording_consent_at"] == "2026-08-07"
    assert detail["recording_consent_note"] == "수퍼비전용, 학년도 말까지"
    assert (
        client.patch(
            f"/api/students/{student['id']}", json={"recording_consent_at": "1999-01-01"}, headers=me
        ).status_code
        == 422
    )
    assert client.get(f"/api/students/{student['id']}", headers=me).json()["recording_consent_at"] == "2026-08-07"
    assert (
        client.patch(
            f"/api/students/{student['id']}",
            json={"recording_consent_at": None, "recording_consent_note": ""},
            headers=me,
        ).json()["recording_consent_at"]
        is None
    )


def test_upload_transcribes_flags_and_review_then_confirm_deletes_audio(client, login_as, engine, db):
    me = login_as(ME)
    student = student_of(client, me, "2-1-07")
    note = note_of(client, me, student["latest_case"]["id"])
    consent(client, me, student["id"])
    assert upload(client, me, note["id"], name="메모.txt").status_code == 422
    assert upload(client, me, note["id"], data=b"").status_code == 422
    accepted = upload(client, me, note["id"], name="C:\\Users\\me\\5회기_0812.m4a")
    assert accepted.status_code == 202, accepted.text
    made = accepted.json()
    assert made["status"] == "done"
    assert made["source"] == "audio"
    assert made["file_name"] == "5회기_0812.m4a"
    assert [row["text"] for row in made["segments"]] == [row["text"] for row in FAKE_ROWS]
    assert made["flags_left"] == 1
    assert made["audio_seconds"] == 39
    assert made["audio_available"] is True
    assert made["model_name"]
    assert made["transcribed_at"]
    assert engine.calls == [b"fake-audio-bytes"]
    stored = db.get(Transcript, made["id"])
    on_disk = audio_store.path_for(stored.id).read_bytes()
    assert b"fake-audio-bytes" not in on_disk
    assert on_disk != b"fake-audio-bytes"
    assert audio_store.load(stored.audio_path, stored.id) == b"fake-audio-bytes"
    with pytest.raises(DecryptError):
        audio_store.load(stored.audio_path, stored.id + 1)
    assert upload(client, me, note["id"]).status_code == 409
    detail = client.get(f"/api/cases/{student['latest_case']['id']}", headers=me).json()
    assert next(row for row in detail["notes"] if row["id"] == note["id"])["transcript_status"] == "done"
    audio = client.get(f"/api/transcripts/{made['id']}/audio", headers=me)
    assert audio.status_code == 200
    assert audio.content == b"fake-audio-bytes"
    assert audio.headers["content-type"].startswith("audio/mp4")
    # 확인하지 않은 구간이 있으면 확정할 수 없다
    refused = client.post(f"/api/transcripts/{made['id']}/confirm", headers=me)
    assert refused.status_code == 422
    assert "확인 필요 1곳" in refused.json()["detail"]
    rows = [
        {"text": "지난주에 잠은 좀 어땠어?", "speaker": "counselor", "done": False},
        {"text": "그냥… 새벽에 자주 깨요.", "speaker": "student", "done": True},
        {"text": "새벽에 깨고, 개학 생각을 하면 더 걱정이 되는구나.", "speaker": "counselor", "done": False},
    ]
    assert client.patch(f"/api/transcripts/{made['id']}", json={"segments": rows[:2]}, headers=me).status_code == 409
    saved = client.patch(f"/api/transcripts/{made['id']}", json={"segments": rows}, headers=me)
    assert saved.status_code == 200, saved.text
    assert saved.json()["flags_left"] == 0
    assert saved.json()["segments"][1] == {
        "no": 2,
        "start": 3.5,
        "end": 8.0,
        "speaker": "student",
        "text": "그냥… 새벽에 자주 깨요.",
        "flag": True,
        "done": True,
    }
    confirmed = client.post(f"/api/transcripts/{made['id']}/confirm", headers=me).json()
    assert confirmed["status"] == "confirmed"
    assert confirmed["confirmed_at"]
    assert confirmed["audio_available"] is False
    assert confirmed["audio_deleted_at"]
    assert not audio_store.path_for(made["id"]).exists()
    assert client.get(f"/api/transcripts/{made['id']}/audio", headers=me).status_code == 404
    assert client.post(f"/api/transcripts/{made['id']}/confirm", headers=me).status_code == 200
    assert client.delete(f"/api/transcripts/{made['id']}", headers=me).status_code == 409
    page = client.get(f"/api/notes/{note['id']}/transcript", headers=me).json()
    assert page["transcript"]["status"] == "confirmed"
    assert page["transcript"]["segments"][0]["speaker"] == "counselor"
    assert actions(db, "upload_transcript") == [f"note {note['id']} .m4a 0KB"]
    assert actions(db, "play_audio") == [None]
    assert actions(db, "edit_transcript") == ["3줄"]
    assert actions(db, "confirm_transcript") == ["3줄 음성 삭제"]
    assert len(actions(db, "view_transcript")) >= 1


def test_typed_transcript_and_delete_before_confirm(client, login_as, engine, db):
    me = login_as(ME)
    student = student_of(client, me, "3-2-12")
    note = note_of(client, me, student["latest_case"]["id"])
    assert (
        client.post(f"/api/notes/{note['id']}/transcript/typed", json={"text": "  \n\n"}, headers=me).status_code == 422
    )
    made = client.post(
        f"/api/notes/{note['id']}/transcript/typed",
        json={
            "text": "상담사: 지난주에 잠은 좀 어땠어?\n학생: 그냥 새벽에 자주 깨요.\n\n힘든 걸 혼자 안고 있었구나.\n상: \n"
        },
        headers=me,
    )
    assert made.status_code == 201, made.text
    body = made.json()
    assert body["source"] == "typed"
    assert body["status"] == "done"
    assert body["audio_available"] is False
    assert body["flags_left"] == 0
    assert [(row["speaker"], row["text"], row["start"]) for row in body["segments"]] == [
        ("counselor", "지난주에 잠은 좀 어땠어?", None),
        ("student", "그냥 새벽에 자주 깨요.", None),
        (None, "힘든 걸 혼자 안고 있었구나.", None),
    ]
    assert client.delete(f"/api/transcripts/{body['id']}/audio", headers=me).status_code == 204
    assert client.delete(f"/api/transcripts/{body['id']}", headers=me).status_code == 204
    assert client.get(f"/api/notes/{note['id']}/transcript", headers=me).json()["transcript"] is None
    assert actions(db, "upload_transcript") == [f"note {note['id']} typed 3줄"]
    assert actions(db, "delete_transcript") == [f"note {note['id']} done"]


def test_failed_transcription_can_be_retried_and_audio_deleted_early(client, login_as, engine, db):
    me = login_as(ME)
    student = student_of(client, me, "2-1-07")
    note = note_of(client, me, student["latest_case"]["id"])
    consent(client, me, student["id"])
    engine.fail = ValueError("bad container")
    failed = upload(client, me, note["id"]).json()
    assert failed["status"] == "failed"
    assert "읽지 못했습니다" in failed["error"]
    assert failed["audio_available"] is True
    assert client.patch(f"/api/transcripts/{failed['id']}", json={"segments": []}, headers=me).status_code == 409
    assert client.post(f"/api/transcripts/{failed['id']}/confirm", headers=me).status_code == 409
    engine.fail = None
    retried = client.post(f"/api/transcripts/{failed['id']}/retry", headers=me)
    assert retried.status_code == 200
    assert retried.json()["status"] == "done"
    assert len(engine.calls) == 2
    assert client.post(f"/api/transcripts/{failed['id']}/retry", headers=me).status_code == 409
    assert client.delete(f"/api/transcripts/{failed['id']}/audio", headers=me).status_code == 204
    after = client.get(f"/api/notes/{note['id']}/transcript", headers=me).json()["transcript"]
    assert after["audio_available"] is False
    assert after["audio_deleted_at"]
    assert after["status"] == "done"
    assert client.get(f"/api/transcripts/{failed['id']}/audio", headers=me).status_code == 404
    assert actions(db, "retry_transcript") == [None]
    assert actions(db, "delete_audio") == [None]


def test_engine_missing_and_size_limit(client, login_as, engine, monkeypatch):
    me = login_as(ME)
    student = student_of(client, me, "2-1-07")
    note = note_of(client, me, student["latest_case"]["id"])
    consent(client, me, student["id"])
    monkeypatch.setattr("app.routers.transcripts.MAX_AUDIO_BYTES", 10)
    big = upload(client, me, note["id"], data=b"x" * 11)
    assert big.status_code == 413
    assert "파일이 큽니다" in big.json()["detail"]
    monkeypatch.setattr(
        stt, "status", lambda: {"available": False, "model": "turbo", "reason": "음성 인식 모델(turbo)이 없습니다."}
    )
    assert client.get(f"/api/notes/{note['id']}/transcript", headers=me).json()["engine"]["available"] is False
    refused = upload(client, me, note["id"])
    assert refused.status_code == 503
    assert "모델" in refused.json()["detail"]


def test_other_counselor_sees_nothing(client, login_as, engine):
    me, other = login_as(ME), login_as(OTHER)
    student = student_of(client, me, "2-1-07")
    note = note_of(client, me, student["latest_case"]["id"])
    consent(client, me, student["id"])
    made = upload(client, me, note["id"]).json()
    assert client.get(f"/api/notes/{note['id']}/transcript", headers=other).status_code == 404
    assert client.get(f"/api/transcripts/{made['id']}/audio", headers=other).status_code == 404
    assert client.patch(f"/api/transcripts/{made['id']}", json={"segments": []}, headers=other).status_code == 404
    assert client.delete(f"/api/transcripts/{made['id']}", headers=other).status_code == 404
    assert client.get(f"/api/notes/{note['id']}/transcript").status_code == 401


def test_requeue_pending_on_startup(client, login_as, engine, db):
    me = login_as(ME)
    student = student_of(client, me, "2-1-07")
    consent(client, me, student["id"])
    first = note_of(client, me, student["latest_case"]["id"])
    second = note_of(client, me, student["latest_case"]["id"], content="둘째")
    a = db.get(Transcript, upload(client, me, first["id"]).json()["id"])
    b = db.get(Transcript, upload(client, me, second["id"]).json()["id"])
    a.status, b.status = "running", "queued"
    audio_store.delete(b.audio_path)
    db.commit()
    assert stt.requeue_pending(db) == 1
    db.refresh(a), db.refresh(b)
    assert a.status == "queued"
    assert a.progress == 0
    assert b.status == "failed"
    assert "다시 업로드해" in b.error


def test_status_only_looks_for_the_package(monkeypatch):
    code = "import sys; from app.services import stt; print(stt.status()['available'], 'faster_whisper' in sys.modules)"
    seen = subprocess.run(
        [sys.executable, "-c", code], cwd=Path(__file__).parents[1], capture_output=True, encoding="utf-8", timeout=60
    )
    assert seen.returncode == 0, seen.stderr[-2000:]
    assert seen.stdout.split()[1] == "False"
    monkeypatch.setitem(sys.modules, "faster_whisper", None)
    missing = stt.status()
    assert missing["available"] is False
    assert "설치되지 않았습니다" in missing["reason"]


def test_typed_segments_and_flags():
    rows = stt.typed_segments("상담사: 안녕\n내담자: 네\n\n보호자: 왔어요\n그냥 한 줄\n")
    assert [(row["speaker"], row["text"]) for row in rows] == [
        ("counselor", "안녕"),
        ("student", "네"),
        ("other", "왔어요"),
        (None, "그냥 한 줄"),
    ]
    assert [row["no"] for row in rows] == [1, 2, 3, 4]
    assert (
        stt.flags_left([{"flag": True, "done": False}, {"flag": True, "done": True}, {"flag": False, "done": False}])
        == 1
    )
    assert stt.plain_reason(stt.EngineError("모델이 없습니다")) == "모델이 없습니다"
    assert "읽지 못했습니다" in stt.plain_reason(ValueError("x"))
    assert "오류" in stt.plain_reason(RuntimeError("x"))
