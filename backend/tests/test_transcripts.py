"""축어록 (F12, 결정 23): 녹음 동의가 있어야 올림(422), 파일 모양 · 크기(422 · 413), 엔진 없으면 503, 올리면 암호화해 두고 변환(가짜 엔진 · INLINE) → done과 '확인 필요',
음성 듣기 · 먼저 지우기, 검수 저장(발화 수 그대로), 확정은 확인 필요가 0이어야 하고 음성을 지움, 직접 입력, 실패 → 다시, 지우기(확정은 409), 남의 학생은 404,
케이스 화면 NoteOut의 transcript_status, 학생 정보의 녹음 동의 칸, 접속기록, 서버 켤 때 다시 줄에(requeue_pending)."""
import queue
import subprocess
import sys
from datetime import timedelta
from io import BytesIO
from pathlib import Path

import pytest

from app.core import audio_store
from app.core.clock import now_kst
from app.models import AuditLog, Transcript
from app.services import stt

ME, OTHER = "test@school.kr", "other@school.kr"
NOTE = {"kind": "student", "content": "회기", "method": "in_person", "minutes": 45, "neis_type": "학업"}
FAKE_ROWS = [
    {"no": 1, "start": 0.0, "end": 3.2, "speaker": None, "text": "지난주에 잠은 좀 어땠어?", "flag": False, "done": False},
    {"no": 2, "start": 3.5, "end": 8.0, "speaker": None, "text": "그냥 새벽에 자주 깨요.", "flag": True, "done": False},
    {"no": 3, "start": 8.4, "end": 12.0, "speaker": None, "text": "새벽에 깨고 개학 생각을 하면 더 걱정이 되는구나.", "flag": False, "done": False},
]


class FakeEngine:
    """가짜 엔진 — 받은 바이트를 기억하고 정해진 발화를 돌려준다. fail이면 터진다(변환 실패 경로)"""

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
    """가짜 엔진 · 그 자리에서 변환(INLINE) · 엔진 있음 · 음성 폴더는 시험 임시 폴더"""
    fake = FakeEngine()
    monkeypatch.setattr(stt, "ENGINE", fake)
    monkeypatch.setattr(stt, "INLINE", True)
    monkeypatch.setattr(stt, "status", lambda: {"available": True, "model": "fake", "reason": None})
    monkeypatch.setattr(audio_store, "AUDIO_DIR", tmp_path / "audio")
    monkeypatch.setattr(stt, "_queue", queue.Queue())   # 시험의 줄은 따로 — 모듈 줄에 번호가 남으면 다른 시험이 켠 서버(lifespan)의 작업 스레드가 집어 모듈 엔진(개발 DB)으로 간다
    return fake


def student_of(client, headers, code):
    return next(row for row in client.get("/api/students", headers=headers).json() if row["display_code"] == code)


def note_of(client, headers, case_id, **changes):
    response = client.post(f"/api/cases/{case_id}/notes", json={**NOTE, "held_at": (now_kst() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"), **changes}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def consent(client, headers, student_id, day="2026-08-07"):
    response = client.patch(f"/api/students/{student_id}", json={"recording_consent_at": day, "recording_consent_note": "수퍼비전용, 학년도 말까지"}, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def upload(client, headers, note_id, name="5회기.m4a", data=b"fake-audio-bytes"):
    return client.post(f"/api/notes/{note_id}/transcript", files={"file": (name, BytesIO(data), "audio/mp4")}, headers=headers)


def actions(db, action):
    return [row.detail for row in db.query(AuditLog).filter(AuditLog.action == action).order_by(AuditLog.id)]


def test_recording_consent_lives_in_student_info_and_gates_upload(client, login_as, engine):
    me = login_as(ME)
    student = student_of(client, me, "2-1-07")
    case_id = student["latest_case"]["id"]
    note = note_of(client, me, case_id)
    page = client.get(f"/api/notes/{note['id']}/transcript", headers=me).json()
    assert page["transcript"] is None and page["recording_consent_at"] is None and page["engine"]["available"] is True and page["session"] >= 1
    assert page["student"]["display_code"] == "2-1-07" and page["note"]["id"] == note["id"]
    refused = upload(client, me, note["id"])
    assert refused.status_code == 422 and "녹음 동의일" in refused.json()["detail"]
    detail = consent(client, me, student["id"])
    assert detail["recording_consent_at"] == "2026-08-07" and detail["recording_consent_note"] == "수퍼비전용, 학년도 말까지"
    assert client.patch(f"/api/students/{student['id']}", json={"recording_consent_at": "1999-01-01"}, headers=me).status_code == 422   # 동의일 범위(2000년~오늘)
    assert client.get(f"/api/students/{student['id']}", headers=me).json()["recording_consent_at"] == "2026-08-07"
    assert client.patch(f"/api/students/{student['id']}", json={"recording_consent_at": None, "recording_consent_note": ""}, headers=me).json()["recording_consent_at"] is None


def test_upload_transcribes_flags_and_review_then_confirm_deletes_audio(client, login_as, engine, db):
    me = login_as(ME)
    student = student_of(client, me, "2-1-07")
    note = note_of(client, me, student["latest_case"]["id"])
    consent(client, me, student["id"])
    assert upload(client, me, note["id"], name="메모.txt").status_code == 422   # 녹음 파일만
    assert upload(client, me, note["id"], data=b"").status_code == 422   # 빈 파일
    accepted = upload(client, me, note["id"], name="C:\\Users\\me\\5회기_0812.m4a")
    assert accepted.status_code == 202, accepted.text
    made = accepted.json()
    assert made["status"] == "done" and made["source"] == "audio" and made["file_name"] == "5회기_0812.m4a"   # INLINE이라 바로 변환됐다
    assert [row["text"] for row in made["segments"]] == [row["text"] for row in FAKE_ROWS] and made["flags_left"] == 1 and made["audio_seconds"] == 39
    assert made["audio_available"] is True and made["model_name"] and made["transcribed_at"]
    assert engine.calls == [b"fake-audio-bytes"]   # 엔진은 풀어 낸 원본 바이트를 받는다
    stored = db.get(Transcript, made["id"])
    on_disk = audio_store.path_for(stored.id).read_bytes()
    assert b"fake-audio-bytes" not in on_disk and on_disk != b"fake-audio-bytes"   # 디스크엔 암호문뿐
    assert audio_store.load(stored.audio_path, stored.id) == b"fake-audio-bytes"
    with pytest.raises(Exception):
        audio_store.load(stored.audio_path, stored.id + 1)   # 다른 축어록 번호(이름표)로는 풀리지 않는다
    assert upload(client, me, note["id"]).status_code == 409   # 회기에 하나뿐
    # 케이스 화면의 일지 줄에 상태가 실린다
    detail = client.get(f"/api/cases/{student['latest_case']['id']}", headers=me).json()
    assert next(row for row in detail["notes"] if row["id"] == note["id"])["transcript_status"] == "done"
    # 음성 듣기
    audio = client.get(f"/api/transcripts/{made['id']}/audio", headers=me)
    assert audio.status_code == 200 and audio.content == b"fake-audio-bytes" and audio.headers["content-type"].startswith("audio/mp4")
    # 확인 필요가 남아 있으면 확정 안 됨
    refused = client.post(f"/api/transcripts/{made['id']}/confirm", headers=me)
    assert refused.status_code == 422 and "확인 필요 1곳" in refused.json()["detail"]
    # 검수 저장: 발화자 · 글 · 확인 표시
    rows = [{"text": "지난주에 잠은 좀 어땠어?", "speaker": "counselor", "done": False},
            {"text": "그냥… 새벽에 자주 깨요.", "speaker": "student", "done": True},
            {"text": "새벽에 깨고, 개학 생각을 하면 더 걱정이 되는구나.", "speaker": "counselor", "done": False}]
    assert client.patch(f"/api/transcripts/{made['id']}", json={"segments": rows[:2]}, headers=me).status_code == 409   # 발화 수가 다르면 거절
    saved = client.patch(f"/api/transcripts/{made['id']}", json={"segments": rows}, headers=me)
    assert saved.status_code == 200, saved.text
    assert saved.json()["flags_left"] == 0 and saved.json()["segments"][1] == {"no": 2, "start": 3.5, "end": 8.0, "speaker": "student", "text": "그냥… 새벽에 자주 깨요.", "flag": True, "done": True}
    confirmed = client.post(f"/api/transcripts/{made['id']}/confirm", headers=me).json()
    assert confirmed["status"] == "confirmed" and confirmed["confirmed_at"] and confirmed["audio_available"] is False and confirmed["audio_deleted_at"]
    assert not audio_store.path_for(made["id"]).exists()   # 확정하면 음성 삭제
    assert client.get(f"/api/transcripts/{made['id']}/audio", headers=me).status_code == 404
    assert client.post(f"/api/transcripts/{made['id']}/confirm", headers=me).status_code == 200   # 두 번 눌러도 그대로
    assert client.delete(f"/api/transcripts/{made['id']}", headers=me).status_code == 409   # 확정한 축어록은 못 지운다
    page = client.get(f"/api/notes/{note['id']}/transcript", headers=me).json()
    assert page["transcript"]["status"] == "confirmed" and page["transcript"]["segments"][0]["speaker"] == "counselor"
    assert actions(db, "upload_transcript") == [f"note {note['id']} .m4a 0KB"] and actions(db, "play_audio") == [None]
    assert actions(db, "edit_transcript") == ["3줄"] and actions(db, "confirm_transcript") == ["3줄 음성 삭제"]
    assert len(actions(db, "view_transcript")) >= 1   # 발화가 실린 화면만 기록(변환 전 첫 화면은 기록하지 않았다)


def test_typed_transcript_and_delete_before_confirm(client, login_as, engine, db):
    me = login_as(ME)
    student = student_of(client, me, "3-2-12")   # 녹음 동의 없음 — 직접 입력엔 동의 조건이 없다
    note = note_of(client, me, student["latest_case"]["id"])
    assert client.post(f"/api/notes/{note['id']}/transcript/typed", json={"text": "  \n\n"}, headers=me).status_code == 422
    made = client.post(f"/api/notes/{note['id']}/transcript/typed", json={"text": "상담사: 지난주에 잠은 좀 어땠어?\n학생: 그냥 새벽에 자주 깨요.\n\n힘든 걸 혼자 안고 있었구나.\n상: \n"}, headers=me)
    assert made.status_code == 201, made.text
    body = made.json()
    assert body["source"] == "typed" and body["status"] == "done" and body["audio_available"] is False and body["flags_left"] == 0
    assert [(row["speaker"], row["text"], row["start"]) for row in body["segments"]] == [("counselor", "지난주에 잠은 좀 어땠어?", None), ("student", "그냥 새벽에 자주 깨요.", None), (None, "힘든 걸 혼자 안고 있었구나.", None)]
    assert client.delete(f"/api/transcripts/{body['id']}/audio", headers=me).status_code == 204   # 음성이 없어도 조용히
    assert client.delete(f"/api/transcripts/{body['id']}", headers=me).status_code == 204
    assert client.get(f"/api/notes/{note['id']}/transcript", headers=me).json()["transcript"] is None
    assert actions(db, "upload_transcript") == [f"note {note['id']} typed 3줄"] and actions(db, "delete_transcript") == [f"note {note['id']} done"]


def test_failed_transcription_can_be_retried_and_audio_deleted_early(client, login_as, engine, db):
    me = login_as(ME)
    student = student_of(client, me, "2-1-07")
    note = note_of(client, me, student["latest_case"]["id"])
    consent(client, me, student["id"])
    engine.fail = ValueError("bad container")
    failed = upload(client, me, note["id"]).json()
    assert failed["status"] == "failed" and "읽지 못했습니다" in failed["error"] and failed["audio_available"] is True
    assert client.patch(f"/api/transcripts/{failed['id']}", json={"segments": []}, headers=me).status_code == 409   # 변환 전엔 검수 저장 없음
    assert client.post(f"/api/transcripts/{failed['id']}/confirm", headers=me).status_code == 409
    engine.fail = None
    retried = client.post(f"/api/transcripts/{failed['id']}/retry", headers=me)
    assert retried.status_code == 200 and retried.json()["status"] == "done" and len(engine.calls) == 2
    assert client.post(f"/api/transcripts/{failed['id']}/retry", headers=me).status_code == 409   # 실패한 것만 다시
    assert client.delete(f"/api/transcripts/{failed['id']}/audio", headers=me).status_code == 204   # 확정 전에 음성만 먼저
    after = client.get(f"/api/notes/{note['id']}/transcript", headers=me).json()["transcript"]
    assert after["audio_available"] is False and after["audio_deleted_at"] and after["status"] == "done"
    assert client.get(f"/api/transcripts/{failed['id']}/audio", headers=me).status_code == 404
    assert actions(db, "retry_transcript") == [None] and actions(db, "delete_audio") == [None]


def test_engine_missing_and_size_limit(client, login_as, engine, monkeypatch):
    me = login_as(ME)
    student = student_of(client, me, "2-1-07")
    note = note_of(client, me, student["latest_case"]["id"])
    consent(client, me, student["id"])
    monkeypatch.setattr("app.routers.transcripts.MAX_AUDIO_BYTES", 10)
    big = upload(client, me, note["id"], data=b"x" * 11)
    assert big.status_code == 413 and "파일이 큽니다" in big.json()["detail"]
    monkeypatch.setattr(stt, "status", lambda: {"available": False, "model": "turbo", "reason": "음성 인식 모델(turbo)이 없습니다."})
    assert client.get(f"/api/notes/{note['id']}/transcript", headers=me).json()["engine"]["available"] is False
    refused = upload(client, me, note["id"])
    assert refused.status_code == 503 and "모델" in refused.json()["detail"]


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
    """서버가 꺼져 queued · running에 멈춘 축어록: 음성이 남아 있으면 다시 줄에, 없으면 failed"""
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
    assert a.status == "queued" and a.progress == 0 and b.status == "failed" and "다시 업로드해" in b.error


def test_status_only_looks_for_the_package(monkeypatch):
    """엔진 상태를 묻는 것만으로 음성 인식 패키지를 불러오지 않는다: 축어록 화면을 열 때마다 묻는 값이라, 불러오면 첫 화면이 몇 초씩 늦어진다.
    다른 테스트가 먼저 불러왔을 수 있으니 새 파이썬에서 본다. 패키지가 없는 PC에서는 설치하라고 알린다"""
    code = "import sys; from app.services import stt; print(stt.status()['available'], 'faster_whisper' in sys.modules)"
    seen = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).parents[1], capture_output=True, encoding="utf-8", timeout=60)
    assert seen.returncode == 0, seen.stderr[-2000:]
    assert seen.stdout.split()[1] == "False"
    monkeypatch.setitem(sys.modules, "faster_whisper", None)   # 설치하지 않은 PC처럼
    missing = stt.status()
    assert missing["available"] is False and "설치되지 않았습니다" in missing["reason"]


def test_typed_segments_and_flags():
    rows = stt.typed_segments("상담사: 안녕\n내담자: 네\n\n보호자: 왔어요\n그냥 한 줄\n")
    assert [(row["speaker"], row["text"]) for row in rows] == [("counselor", "안녕"), ("student", "네"), ("other", "왔어요"), (None, "그냥 한 줄")]
    assert [row["no"] for row in rows] == [1, 2, 3, 4]
    assert stt.flags_left([{"flag": True, "done": False}, {"flag": True, "done": True}, {"flag": False, "done": False}]) == 1
    assert stt.plain_reason(stt.EngineError("모델이 없습니다")) == "모델이 없습니다"
    assert "읽지 못했습니다" in stt.plain_reason(ValueError("x")) and "오류" in stt.plain_reason(RuntimeError("x"))
    assert stt.seconds_text(2472) == "41분 12초" and stt.seconds_text(39) == "39초" and stt.seconds_text(None) == ""
