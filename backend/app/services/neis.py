"""나이스(NEIS) 분류 목록 — data/neis_types.json 하나를 읽어 '누구와'마다 쓸 수 있는 상담구분을 준다 (F9-a, 결정 37 · 38).

목록은 코드에 박지 않는다 — 분류가 해마다 바뀌어 왔다(2022 초등 '소분류' → 2023~ '상담구분'). 바뀌면 파일만 고친다.
일지 저장 때 상담구분이 그 '누구와'의 목록에 있는지 여기서 본다(없는 값 · 다른 묶음의 값은 422). 화면은 GET /api/notes/neis-types로 같은 파일을 받는다.
"""
import json
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException, status

from ..core import crypto

NEIS_FILE = Path(__file__).resolve().parents[3] / "data" / "neis_types.json"   # 저장소의 data/neis_types.json (기본 제공 검사와 같은 자리)
NEIS_TYPE_BLOCK = 64   # models.SessionNote.neis_type의 채움 크기 — 목록의 값은 이 안에 들어야 한다(결정 32: 값마다 같은 길이)
KIND_LABEL = {"student": "학생", "guardian": "보호자", "teacher": "담임/교사", "other": "기타"}   # 화면의 '누구와'(labels.ts NOTE_KIND_LABEL과 같은 글)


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
                raise RuntimeError(f"data/neis_types.json의 상담구분이 너무 깁니다({NEIS_TYPE_BLOCK}바이트 넘음): {value!r} — 값을 줄이거나 "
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
                            detail=f"'{who}' 일지에는 나이스 상담구분을 두지 않습니다. 상담구분을 비우거나 '누구와'를 바꿔 주세요.")
    raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                        detail=f"'{neis_type}'은(는) '{who}' 일지의 나이스 상담구분 목록에 없습니다. 목록에서 골라 주세요.")
