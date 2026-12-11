"""축어록 (F12, 결정 23): 음성 파일 → 이 PC 안에서 글로 → 상담사 검수 → 확정(음성 삭제). 녹음 동의가 전제(가이드 p.18 — 보호자 동의).

GET  /notes/{id}/transcript          화면 한 번에(회기 · 학생 · 동의 · 엔진 · 축어록) — 발화가 있으면 열람 기록 view_transcript
POST /notes/{id}/transcript          음성 올리기(multipart) → 202 queued. 동의 없으면 422, 엔진 없으면 503, 모양 · 크기 422 · 413, 이미 있으면 409
POST /notes/{id}/transcript/typed    직접 입력 → 201 done
PATCH /transcripts/{id}              검수 저장(글 · 발화자 · 확인 표시 — 발화 수는 그대로)
POST /transcripts/{id}/confirm       확정 — '확인 필요'가 남아 있으면 422, 음성 삭제
GET  /transcripts/{id}/audio         음성 듣기(평문은 응답에만, 기록 play_audio)
DELETE /transcripts/{id}/audio       음성만 먼저 지우기
POST /transcripts/{id}/retry         실패한 변환 다시
DELETE /transcripts/{id}             확정 전 축어록 지우기(확정한 것은 상담일지와 함께 폐기 대기 — 409)
모든 주소는 내 학생의 상담일지만(deps.get_my_note · my_transcript — 남의 것은 404)."""
from pathlib import PurePosixPath, PureWindowsPath
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile, status
from sqlalchemy.orm import Session

from ..core import audio_store
from ..core.clock import now_kst
from ..core.config import MAX_AUDIO_MB
from ..database import get_db
from ..deps import get_current_counselor, get_my_note
from ..models import AuditLog, Counselor, SessionNote, Student, Transcript
from ..schemas.transcript import SegmentsIn, TranscriptOut, TranscriptPageOut, TypedIn
from ..services import stt
from ..services.student_rows import student_brief

router = APIRouter()

AUDIO_TYPES = {".m4a": "audio/mp4", ".mp4": "audio/mp4", ".aac": "audio/aac", ".mp3": "audio/mpeg", ".wav": "audio/wav",
               ".webm": "audio/webm", ".ogg": "audio/ogg", ".oga": "audio/ogg", ".flac": "audio/flac", ".wma": "audio/x-ms-wma", ".amr": "audio/amr"}
MAX_AUDIO_BYTES = MAX_AUDIO_MB * 1024 * 1024
FORMATS_TEXT = "m4a, mp3, wav, webm, ogg, aac, flac, wma, amr"


def my_transcript(
        transcript_id: int,
        counselor: Annotated[Counselor, Depends(get_current_counselor)],
        db: Annotated[Session, Depends(get_db)],
) -> Transcript:
    """주소의 축어록이 내 학생의 것이면 돌려준다 — 없거나 남의 것이면 똑같이 404"""
    transcript = (db.query(Transcript).join(Transcript.note).join(SessionNote.student)
                  .filter(Transcript.id == transcript_id, Student.counselor_id == counselor.id).first())
    if transcript is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="축어록을 찾을 수 없습니다.")
    return transcript


def extension_of(filename: str | None) -> str:
    name = filename or ""
    return PurePosixPath(PureWindowsPath(name).name).suffix.lower()   # 브라우저마다 경로를 붙이기도 한다 — 이름만, 확장자만


def session_number(db: Session, note: SessionNote) -> int | None:
    """학생 회기 번호 — 케이스의 살아 있는 학생 회기를 상담 일시순으로 세어 몇 번째인가(케이스 화면의 'N회기'와 같은 셈). 보호자 · 교사 · 접수 전 기록은 없음"""
    if note.kind != "student" or note.case_id is None or note.pre_intake:
        return None
    rows = (db.query(SessionNote.id, SessionNote.held_at)
            .filter(SessionNote.case_id == note.case_id, SessionNote.kind == "student", SessionNote.discarded_at.is_(None), SessionNote.pre_intake.is_(False)).all())
    ordered = [row.id for row in sorted(rows, key=lambda row: (row.held_at, row.id))]
    return ordered.index(note.id) + 1 if note.id in ordered else None


def transcript_out(transcript: Transcript | None) -> dict | None:
    if transcript is None:
        return None
    segments = transcript.segments or []
    return {"id": transcript.id, "source": transcript.source, "status": transcript.status, "progress": transcript.progress, "error": transcript.error,
            "file_name": transcript.file_name, "audio_available": transcript.audio_deleted_at is None and audio_store.exists(transcript.audio_path),
            "audio_seconds": transcript.audio_seconds, "audio_deleted_at": transcript.audio_deleted_at, "segments": segments,
            "flags_left": stt.flags_left(segments), "model_name": transcript.model_name, "transcribed_at": transcript.transcribed_at,
            "confirmed_at": transcript.confirmed_at}


def remove_audio(transcript: Transcript) -> None:
    """음성 파일을 지우고 시각을 적는다 — 확정 · 먼저 지우기 · 축어록 삭제가 같이 쓴다"""
    audio_store.delete(transcript.audio_path)
    if transcript.audio_path is not None and transcript.audio_deleted_at is None:
        transcript.audio_deleted_at = now_kst()


@router.get("/notes/{note_id}/transcript", response_model=TranscriptPageOut)
def read_transcript_page(
    note: Annotated[SessionNote, Depends(get_my_note)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    transcript = note.transcript
    if transcript is not None and transcript.segments:   # 발화(회기 대화 전문)가 실리는 응답만 열람 기록 — 변환 중 진행률 폴링은 기록하지 않는다
        db.add(AuditLog(counselor_id=counselor.id, action="view_transcript", target_type="transcript", target_id=transcript.id, detail=f"note {note.id}"))
        db.commit()
    return {"note": note, "session": session_number(db, note), "student": student_brief(note.student),
            "recording_consent_at": note.student.recording_consent_at, "engine": stt.status(), "transcript": transcript_out(transcript)}


def check_new(note: SessionNote) -> None:
    if note.transcript is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="이 회기엔 이미 축어록이 있습니다. 삭제한 뒤 다시 업로드하세요.")
    if note.discarded_at is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="삭제한 상담일지엔 축어록을 붙일 수 없습니다.")


@router.post("/notes/{note_id}/transcript", status_code=status.HTTP_202_ACCEPTED, response_model=TranscriptOut)
def upload_audio(
    file: UploadFile,
    note: Annotated[SessionNote, Depends(get_my_note)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """음성 파일을 암호화해 두고 변환 줄에 넣는다. 녹음 동의(보호자)가 학생 정보에 있어야 한다 — 가이드 p.18."""
    check_new(note)
    if note.student.recording_consent_at is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="보호자의 녹음 동의일을 학생 정보에 먼저 적어 주세요.")
    engine = stt.status()
    if not engine["available"]:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=engine["reason"])
    extension = extension_of(file.filename)
    if extension not in AUDIO_TYPES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"{FORMATS_TEXT} 녹음 파일만 업로드할 수 있습니다.")
    data = file.file.read(MAX_AUDIO_BYTES + 1)
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail=f"파일이 큽니다({MAX_AUDIO_MB}MB까지). 긴 wav는 m4a나 mp3로 변환해 업로드해 주세요.")
    if not data:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="빈 파일입니다.")
    transcript = Transcript(note_id=note.id, counselor_id=counselor.id, source="audio", status="queued", progress=0,
                            file_name=(PureWindowsPath(file.filename or "").name or "녹음")[:120])
    db.add(transcript)
    db.flush()   # 번호를 받아 파일 이름 · 이름표(AAD)에 쓴다
    transcript.audio_path = str(audio_store.save(data, transcript.id))
    db.add(AuditLog(counselor_id=counselor.id, action="upload_transcript", target_type="transcript", target_id=transcript.id,
                    detail=f"note {note.id} {extension} {len(data) // 1024}KB"))
    db.commit()
    stt.enqueue(transcript.id, db)   # commit 뒤에 — 작업 스레드가 줄을 읽을 때 DB에 있어야 한다
    db.refresh(transcript)
    return transcript_out(transcript)


@router.post("/notes/{note_id}/transcript/typed", status_code=status.HTTP_201_CREATED, response_model=TranscriptOut)
def create_typed(
    body: TypedIn,
    note: Annotated[SessionNote, Depends(get_my_note)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """직접 입력(결정 23) — 줄마다 발화 하나, 바로 검수 단계(done). 녹음이 아니라 동의 조건은 없다(상담일지와 같은 기록)."""
    check_new(note)
    segments = stt.typed_segments(body.text)
    if not segments:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="축어록 글을 적어 주세요.")
    transcript = Transcript(note_id=note.id, counselor_id=counselor.id, source="typed", status="done", progress=100, segments=segments, transcribed_at=now_kst())
    db.add(transcript)
    db.flush()
    db.add(AuditLog(counselor_id=counselor.id, action="upload_transcript", target_type="transcript", target_id=transcript.id, detail=f"note {note.id} typed {len(segments)}줄"))
    db.commit()
    db.refresh(transcript)
    return transcript_out(transcript)


@router.patch("/transcripts/{transcript_id}", response_model=TranscriptOut)
def save_review(
    body: SegmentsIn,
    transcript: Annotated[Transcript, Depends(my_transcript)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """검수 저장 — 발화 수는 그대로, 글 · 발화자 · 확인 표시만. 변환이 끝난 뒤(done · confirmed)에만."""
    if transcript.status not in ("done", "confirmed"):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="변환이 끝난 뒤 수정할 수 있습니다.")
    stored = [dict(row) for row in transcript.segments or []]   # 사본에 적는다 — 읽어 둔 목록을 제자리에서 고치면 ORM이 바뀐 줄 모른다(옛 값과 같아 보여 저장하지 않는다)
    if len(body.segments) != len(stored):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="축어록이 변경되었습니다. 화면을 새로고침한 뒤 다시 저장해 주세요.")
    for row, change in zip(stored, body.segments):
        row["text"], row["speaker"], row["done"] = change.text, change.speaker, bool(change.done)
    transcript.segments = stored
    db.add(AuditLog(counselor_id=counselor.id, action="edit_transcript", target_type="transcript", target_id=transcript.id, detail=f"{len(stored)}줄"))
    db.commit()
    db.refresh(transcript)
    return transcript_out(transcript)


@router.post("/transcripts/{transcript_id}/confirm", response_model=TranscriptOut)
def confirm(
    transcript: Annotated[Transcript, Depends(my_transcript)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """검수 완료 — '확인 필요'가 다 확인되어야 하고, 확정하면 음성을 지운다(결정 23). 확정한 뒤엔 AI 도우미(F13)가 인용할 수 있다."""
    if transcript.status == "confirmed":
        return transcript_out(transcript)
    if transcript.status != "done":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="변환이 끝난 뒤 확정할 수 있습니다.")
    left = stt.flags_left(transcript.segments)
    if left:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"확인 필요 {left}곳이 남았습니다. 각 구간을 들어 보고 '확인함'에 표시해 주세요.")
    transcript.status, transcript.confirmed_at, transcript.confirmed_by = "confirmed", now_kst(), counselor.id
    remove_audio(transcript)
    db.add(AuditLog(counselor_id=counselor.id, action="confirm_transcript", target_type="transcript", target_id=transcript.id,
                    detail=f"{len(transcript.segments or [])}줄" + (" 음성 삭제" if transcript.audio_deleted_at else "")))
    db.commit()
    db.refresh(transcript)
    return transcript_out(transcript)


@router.get("/transcripts/{transcript_id}/audio")
def play_audio(
    transcript: Annotated[Transcript, Depends(my_transcript)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """검수할 때 구간을 들어 본다 — 평문은 응답에만(디스크엔 암호문뿐). 확정하거나 지운 뒤엔 없다."""
    if transcript.audio_deleted_at is not None or not audio_store.exists(transcript.audio_path):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="음성 파일이 없습니다. 확정했거나 삭제한 축어록입니다.")
    data = audio_store.load(transcript.audio_path, transcript.id)
    db.add(AuditLog(counselor_id=counselor.id, action="play_audio", target_type="transcript", target_id=transcript.id))
    db.commit()
    media_type = AUDIO_TYPES.get(extension_of(transcript.file_name), "application/octet-stream")
    return Response(content=data, media_type=media_type, headers={"Cache-Control": "no-store"})


@router.delete("/transcripts/{transcript_id}/audio", status_code=status.HTTP_204_NO_CONTENT)
def delete_audio(
    transcript: Annotated[Transcript, Depends(my_transcript)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """확정 전에 음성만 먼저 지운다 — 변환 중엔 안 된다"""
    if transcript.status in ("queued", "running"):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="변환이 끝난 뒤 삭제할 수 있습니다.")
    remove_audio(transcript)
    db.add(AuditLog(counselor_id=counselor.id, action="delete_audio", target_type="transcript", target_id=transcript.id))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/transcripts/{transcript_id}/retry", response_model=TranscriptOut)
def retry(
    transcript: Annotated[Transcript, Depends(my_transcript)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """실패한 변환을 다시 — 음성이 남아 있어야 한다"""
    if transcript.status != "failed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="실패한 변환만 다시 할 수 있습니다.")
    if transcript.audio_deleted_at is not None or not audio_store.exists(transcript.audio_path):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="음성 파일이 없습니다. 축어록을 삭제하고 다시 업로드해 주세요.")
    engine = stt.status()
    if not engine["available"]:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=engine["reason"])
    transcript.status, transcript.progress, transcript.error = "queued", 0, None
    db.add(AuditLog(counselor_id=counselor.id, action="retry_transcript", target_type="transcript", target_id=transcript.id))
    db.commit()
    stt.enqueue(transcript.id, db)
    db.refresh(transcript)
    return transcript_out(transcript)


@router.delete("/transcripts/{transcript_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_transcript(
    transcript: Annotated[Transcript, Depends(my_transcript)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """확정 전 축어록을 지운다(잘못 올린 파일 · 실패). 확정한 축어록은 상담 기록이라 지우지 않는다 — 상담일지를 지우면 함께 폐기 대기(P5-5)."""
    if transcript.status == "confirmed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="확정한 축어록은 삭제할 수 없습니다. 상담일지를 삭제하면 함께 폐기 대기로 갑니다.")
    if transcript.status == "running":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="변환이 끝난 뒤 삭제할 수 있습니다.")
    remove_audio(transcript)
    db.add(AuditLog(counselor_id=counselor.id, action="delete_transcript", target_type="transcript", target_id=transcript.id, detail=f"note {transcript.note_id} {transcript.status}"))
    db.delete(transcript)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
