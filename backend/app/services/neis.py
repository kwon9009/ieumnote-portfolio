"""나이스(NEIS) 상담 분류.

분류는 해마다 바뀔 수 있어 코드가 아니라 data/neis_types.json에 둔다.
"""
import json
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException, status

from ..core import crypto

NEIS_FILE = Path(__file__).resolve().parents[2] / "data" / "neis_types.json"
# models.SessionNote.neis_type의 암호화 블록 크기. 분류 이름이 이보다 길면 저장할 수 없다
NEIS_TYPE_BLOCK = 64
# labels.ts의 NOTE_KIND_LABEL과 같은 글자
KIND_LABEL = {"student": "학생 본인", "guardian": "보호자", "teacher": "교사", "other": "기타"}


@lru_cache(maxsize=1)
def neis_types() -> dict:
    """분류 파일을 읽는다. 분류 이름이 암호화 블록보다 길지 않은지도 확인한다."""
    with NEIS_FILE.open(encoding="utf-8") as handle:
        data = json.load(handle)
    data = {key: value for key, value in data.items() if not key.startswith("_")}
    for kind in data["kinds"].values():
        for value in kind["types"]:
            try:
                crypto.pack(value, NEIS_TYPE_BLOCK)
            except ValueError:
                raise RuntimeError(f"data/neis_types.json의 상담구분이 너무 깁니다({NEIS_TYPE_BLOCK}바이트 넘음): {value!r}. 값을 줄이거나 "
                                   "models.py session_notes.neis_type의 채움 크기를 늘리세요.") from None
    return data


def types_for(kind: str) -> list[str]:
    """상담 대상에 따라 고를 수 있는 상담구분."""
    return list(neis_types()["kinds"].get(kind, {}).get("types", []))


def check_neis_type(kind: str, neis_type: str | None) -> None:
    """상담구분이 상담 대상에 맞는지 확인한다. 비어 있으면 통과한다."""
    if neis_type is None:
        return
    allowed = types_for(kind)
    if neis_type in allowed:
        return
    who = KIND_LABEL.get(kind, kind)
    if not allowed:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail=f"'{who}' 일지에는 나이스 상담구분을 두지 않습니다. 상담구분을 비우거나 '관계'를 변경해 주세요.")
    raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail=f"'{neis_type}'은(는) '{who}' 일지의 나이스 상담구분 목록에 없습니다. 목록에서 골라 주세요.")


STUDENT_SCHEDULE_KINDS = ("student",)  # 학생 일정의 나이스 분류는 상담일지에 적는다
SCHEDULE_KIND_LABEL = {"program": "프로그램", "admin": "행정 업무", "other": "기타"}


def schedule_groups_for(kind: str) -> list[str]:
    """일정 유형에 따라 고를 수 있는 중분류."""
    return list(neis_types().get("schedule_kinds", {}).get(kind, {}).get("groups", []))


def schedule_default_type(kind: str) -> str | None:
    """일정 종류의 기본 상담구분."""
    return neis_types().get("schedule_kinds", {}).get(kind, {}).get("default")


def types_in_group(group: str) -> list[str]:
    """중분류에 속한 상담구분."""
    for category in neis_types().get("tree", {}).values():
        if group in category:
            return list(category[group])
    return []


def check_schedule_neis(kind: str, group: str | None, neis_type: str | None, *, default_group: str | None = None) -> str | None:
    """일정의 중분류와 상담구분이 맞는지 확인하고, 저장할 중분류를 돌려준다.

    고를 수 있는 중분류가 하나뿐이면 자동으로 채운다.
    """
    label = SCHEDULE_KIND_LABEL.get(kind, kind)
    if kind in STUDENT_SCHEDULE_KINDS:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail="학생 일정의 나이스 칸은 상담일지에 적습니다. 일정에는 두지 않습니다.")
    groups = schedule_groups_for(kind)
    if not groups:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail=f"'{label}' 일정은 나이스에 업로드하지 않습니다. 업로드할 일이면 종류를 학급 검사, 연계 회의, 행정 업무 가운데 하나로 변경해 주세요.")
    if group is None and len(groups) == 1:
        group = groups[0]
    if group is None and default_group in groups:
        group = default_group
    if group not in groups:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail=(f"'{group}'은(는) '{label}' 일정의 나이스 중분류 목록에 없습니다. 목록에서 골라 주세요." if group
                                    else f"'{label}' 일정은 나이스 중분류를 골라야 합니다."))
    if neis_type is not None and neis_type not in types_in_group(group):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail=f"'{neis_type}'은(는) '{group}'의 상담구분 목록에 없습니다. 목록에서 골라 주세요.")
    return group
