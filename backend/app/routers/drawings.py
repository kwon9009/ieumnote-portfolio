"""그림검사 기록 API. HTP(집, 나무, 사람)와 KFD(동적 가족화).

채점할 문항이 없어 실시가 아니라 기록으로 다룬다. 그림 파일은 DB에 암호화해서 넣는다.
백업이 DB 파일만 담기 때문에 따로 두면 복원할 때 빠진다.
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Response, UploadFile, status
from sqlalchemy.orm import Session

from ..core.clock import now_kst
from ..database import get_db
from ..deps import claim_student, get_current_counselor, get_my_student, mine_or_unassigned
from ..models import AuditLog, Counselor, DrawingImage, DrawingRecord, Student
from ..schemas.drawing import IMAGE_PARTS, DrawingImageOut, DrawingRecordIn, DrawingRecordOut

router = APIRouter()

EARLIEST_TESTED_ON = date(2000, 1, 1)
MAX_IMAGE_MB = 4
MAX_IMAGE_BYTES = MAX_IMAGE_MB * 1024 * 1024  # 화면에서 긴 변 1600px의 JPEG로 줄여 올린다
# 파일 이름과 Content-Type은 믿지 않고 파일 앞부분으로 형식을 확인한다
IMAGE_MAGIC = ((b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG\r\n\x1a\n", "image/png"))


def image_type(data: bytes) -> str | None:
    """JPEG, PNG, WEBP면 MIME 형식, 아니면 None."""
    for magic, media in IMAGE_MAGIC:
        if data.startswith(magic):
            return media
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def image_out(image: DrawingImage) -> dict:
    return {
        "id": image.id,
        "part": image.part,
        "content_type": image.content_type,
        "size": image.size,
        "created_at": image.created_at,
    }


def record_out(record: DrawingRecord, recorder_name: str | None) -> dict:
    """화면에 보낼 기록. 그림은 정보만 넣는다."""
    return {
        "id": record.id,
        "student_id": record.student_id,
        "kind": record.kind,
        "tested_on": record.tested_on,
        "minutes": record.minutes,
        "layout": record.layout,
        "inquiry": record.inquiry or {},
        "observation": record.observation,
        "opinion": record.opinion,
        "images": [image_out(image) for image in record.images],
        "recorded_by_name": recorder_name,
        "created_at": record.created_at,
        "updated_at": record.updated_at,
    }


def _check_date(tested_on: date) -> None:
    today = now_kst().date()
    if tested_on > today:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="실시일은 오늘 이후일 수 없습니다."
        )
    if tested_on < EARLIEST_TESTED_ON:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="실시일의 연도를 확인해 주세요. (2000년 이후)"
        )


def _apply(record: DrawingRecord, body: DrawingRecordIn) -> None:
    record.tested_on = body.tested_on
    record.minutes = body.minutes
    record.layout = body.layout
    inquiry = {part: text.strip() for part, text in body.inquiry.items() if text.strip()}
    record.inquiry = inquiry or None
    record.observation = (body.observation or "").strip() or None
    record.opinion = (body.opinion or "").strip() or None


def get_my_record(
    record_id: int,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
) -> DrawingRecord:
    """내 학생이나 담당이 없는 학생의 그림검사 기록이면 돌려준다."""
    record = (
        db.query(DrawingRecord)
        .join(Student, Student.id == DrawingRecord.student_id)
        .filter(DrawingRecord.id == record_id)
        .filter(mine_or_unassigned(counselor))
        .first()
    )
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="그림검사 기록을 찾을 수 없습니다.")
    return record


def get_my_image(
    image_id: int,
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
) -> DrawingImage:
    image = (
        db.query(DrawingImage)
        .join(DrawingRecord, DrawingRecord.id == DrawingImage.record_id)
        .join(Student, Student.id == DrawingRecord.student_id)
        .filter(DrawingImage.id == image_id)
        .filter(mine_or_unassigned(counselor))
        .first()
    )
    if image is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="그림을 찾을 수 없습니다.")
    return image


@router.post(
    "/students/{student_id}/drawing-records", status_code=status.HTTP_201_CREATED, response_model=DrawingRecordOut
)
def create_drawing_record(
    body: DrawingRecordIn,
    student: Annotated[Student, Depends(get_my_student)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """그림검사 기록을 만든다. 그림은 이어서 따로 올린다."""
    _check_date(body.tested_on)
    claim_student(db, student, counselor)
    record = DrawingRecord(student_id=student.id, counselor_id=counselor.id, kind=body.kind)
    _apply(record, body)
    db.add(record)
    db.flush()
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="create_drawing",
            target_type="drawing",
            target_id=record.id,
            detail=body.kind,
        )
    )
    db.commit()
    db.refresh(record)
    return record_out(record, counselor.name)


@router.patch("/drawing-records/{record_id}", response_model=DrawingRecordOut)
def update_drawing_record(
    body: DrawingRecordIn,
    record: Annotated[DrawingRecord, Depends(get_my_record)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """기록을 고친다. 모든 칸을 다시 받는다."""
    _check_date(body.tested_on)
    if body.kind != record.kind:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="검사 종류는 변경할 수 없습니다. 새로 기록해 주세요.",
        )
    if any(image.part not in IMAGE_PARTS[body.layout] for image in record.images):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="그림 방식을 변경하려면 붙인 그림을 먼저 삭제해 주세요.",
        )
    _apply(record, body)
    record.updated_at = now_kst()
    db.add(AuditLog(counselor_id=counselor.id, action="update_drawing", target_type="drawing", target_id=record.id))
    db.commit()
    db.refresh(record)
    recorder = db.get(Counselor, record.counselor_id)
    return record_out(record, recorder.name if recorder else None)


@router.delete("/drawing-records/{record_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_drawing_record(
    record: Annotated[DrawingRecord, Depends(get_my_record)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """기록과 그림을 함께 지운다."""
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="delete_drawing",
            target_type="drawing",
            target_id=record.id,
            detail=f"{len(record.images)} images",
        )
    )
    db.delete(record)
    db.commit()


@router.post("/drawing-records/{record_id}/images", status_code=status.HTTP_201_CREATED, response_model=DrawingImageOut)
def add_drawing_image(
    file: UploadFile,
    part: Annotated[str, Form()],
    record: Annotated[DrawingRecord, Depends(get_my_record)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """그림을 한 장 붙인다(JPEG, PNG, WEBP, 4MB까지)."""
    if part not in IMAGE_PARTS[record.layout]:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="이 그림 방식에 없는 자리입니다.")
    data = file.file.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"그림 파일이 큽니다({MAX_IMAGE_MB}MB까지). 사진을 줄여 업로드해 주세요.",
        )
    media_type = image_type(data)
    if media_type is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="JPG, PNG, WEBP 그림 파일만 붙일 수 있습니다."
        )
    for old in [image for image in record.images if image.part == part]:
        db.delete(old)
    image = DrawingImage(record_id=record.id, part=part, content_type=media_type, size=len(data), data=data)
    db.add(image)
    record.updated_at = now_kst()
    db.flush()
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="add_drawing_image",
            target_type="drawing",
            target_id=record.id,
            detail=f"{part} {media_type} {len(data) // 1024}KB",
        )
    )
    db.commit()
    db.refresh(image)
    return image_out(image)


@router.get("/drawing-images/{image_id}")
def read_drawing_image(
    image: Annotated[DrawingImage, Depends(get_my_image)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """그림 이미지. 브라우저에 캐시하지 않는다."""
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="view_drawing_image",
            target_type="drawing",
            target_id=image.record_id,
            detail=image.part,
        )
    )
    db.commit()
    return Response(content=image.data, media_type=image.content_type, headers={"Cache-Control": "no-store"})


@router.delete("/drawing-images/{image_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_drawing_image(
    image: Annotated[DrawingImage, Depends(get_my_image)],
    counselor: Annotated[Counselor, Depends(get_current_counselor)],
    db: Annotated[Session, Depends(get_db)],
):
    """그림 한 장을 지운다."""
    db.add(
        AuditLog(
            counselor_id=counselor.id,
            action="delete_drawing_image",
            target_type="drawing",
            target_id=image.record_id,
            detail=image.part,
        )
    )
    image.record.updated_at = now_kst()
    db.delete(image)
    db.commit()
