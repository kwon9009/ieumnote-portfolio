"""나이스(NEIS) 분류 목록 — data/neis_types.json 하나를 읽어 '누구와'마다 쓸 수 있는 상담구분을 준다 (F9-a, 결정 37 · 38).

목록은 코드에 박지 않는다 — 분류가 해마다 바뀌어 왔다(2022 초등 '소분류' → 2023~ '상담구분'). 바뀌면 파일만 고친다.
일지 저장 때 상담구분이 그 '누구와'의 목록에 있는지 여기서 본다(없는 값 · 다른 묶음의 값은 422). 화면은 GET /api/notes/neis-types로 같은 파일을 받는다.
"""
import json
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException, status

from ..core import crypto

NEIS_FILE = Path(__file__).resolve().parents[2] / "data" / "neis_types.json"   # backend/data/neis_types.json (기본 제공 검사와 같은 자리)
NEIS_TYPE_BLOCK = 64   # models.SessionNote.neis_type의 채움 크기 — 목록의 값은 이 안에 들어야 한다(결정 32: 값마다 같은 길이)
KIND_LABEL = {"student": "학생 본인", "guardian": "보호자", "teacher": "교사", "other": "기타"}   # 화면의 '누구와'(labels.ts NOTE_KIND_LABEL과 같은 글)


@lru_cache(maxsize=1)
def neis_types() -> dict:
    """파일 그대로(methods · kinds) — 서버가 도는 동안 한 번만 읽는다(파일을 바꾸면 서버를 다시 켠다). 설명 칸('_'로 시작)은 뺀다.
    값이 암호 칸의 채움 크기를 넘으면 그 값을 고른 일지 저장이 깨지므로 여기서 먼저 멈춘다(값을 줄이거나 칸 채움 크기를 늘린다)"""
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
    """그 '누구와'로 고를 수 있는 상담구분 — '기타'는 비어 있다"""
    return list(neis_types()["kinds"].get(kind, {}).get("types", []))


def check_neis_type(kind: str, neis_type: str | None) -> None:
    """상담구분이 그 '누구와'의 나이스 목록에 있는가 — 아니면 422(어느 목록인지 말해 준다). 비어 있으면 통과(아직 안 채움 — 저장을 막지 않는다)"""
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


# ── 학생 없는 일정의 나이스 한 줄 (F9-a2-①a, 결정 40 · 52 · 55) ──
STUDENT_SCHEDULE_KINDS = ("student",)   # 내담자별 일정 — 나이스 칸은 짝이 되는 상담일지에(F9-a · 결정 64). 일정엔 두지 않는다
SCHEDULE_KIND_LABEL = {"program": "프로그램", "admin": "행정 업무", "other": "기타"}


def schedule_groups_for(kind: str) -> list[str]:
    """그 일정 유형으로 고를 수 있는 나이스 중분류 — data의 schedule_kinds(프로그램별 셋, 행정 업무 여덟). 내담자별 · 기타는 비어 있다"""
    return list(neis_types().get("schedule_kinds", {}).get(kind, {}).get("groups", []))


def schedule_default_type(kind: str) -> str | None:
    """종류의 기본 상담구분(학급 검사 '집단 심리검사' · 연계 회의 '외부 전문가 상담의뢰') — 화면이 미리 채운다"""
    return neis_types().get("schedule_kinds", {}).get(kind, {}).get("default")


def types_in_group(group: str) -> list[str]:
    """중분류 하나의 상담구분 목록 — tree에서(중분류 이름은 대분류를 넘어 겹치지 않는다)"""
    for category in neis_types().get("tree", {}).values():
        if group in category:
            return list(category[group])
    return []


def check_schedule_neis(kind: str, group: str | None, neis_type: str | None, *, default_group: str | None = None) -> str | None:
    """일정의 나이스 칸이 맞는 짝인가 — 저장할 중분류를 돌려준다(종류가 하나면 서버가 채움). 아니면 422(어느 목록인지 말해 준다).
    학생 일정 · '기타'엔 나이스 칸을 두지 않는다. 상담구분은 비워도 된다(아직 안 채움 — 내보내기의 '채울 줄')"""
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
    if group is None and default_group in groups:   # 프로그램별: 검사가 있으면 심리검사, 없으면 프로그램 운영 (라우터가 정해 준다)
        group = default_group
    if group not in groups:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail=(f"'{group}'은(는) '{label}' 일정의 나이스 중분류 목록에 없습니다. 목록에서 골라 주세요." if group
                                    else f"'{label}' 일정은 나이스 중분류를 골라야 합니다."))
    if neis_type is not None and neis_type not in types_in_group(group):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail=f"'{neis_type}'은(는) '{group}'의 상담구분 목록에 없습니다. 목록에서 골라 주세요.")
    return group
