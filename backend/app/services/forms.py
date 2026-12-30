"""문서 양식. 상담관리대장, 학생별 상담기록, 상담 사실 확인서의 칸을 화면에서 고친다.

교육청과 학교마다 양식이 달라서 칸의 이름과 순서, 표시 여부를 바꿀 수 있게 했다.
고친 양식만 form_templates에 저장하고, 없으면 공식 서식을 쓴다.

양식(spec)의 모양:

{"title": 문서 제목,
 "groups": [{"key": 묶음 키, "label": 묶음 제목 또는 None,
             "fields": [{"source": 자료 키 또는 None(직접 적는 칸), "label": 칸 이름, "show": 표시 여부, "over": 윗줄 제목 또는 None}]}],
 "texts": {문구 키: 문구}}
"""

import json
from dataclasses import dataclass

from sqlalchemy.orm import Session

from ..core.clock import now_kst
from ..models import Counselor, FormTemplate


@dataclass(frozen=True)
class Source:
    key: str
    label: str
    show: bool = True  # False면 기본 양식에서는 숨긴다
    over: str | None = None  # 대장의 윗줄 제목
    wide: bool = False  # 상담기록에서 한 줄을 다 쓰는 칸


@dataclass(frozen=True)
class Group:
    key: str
    label: str | None  # None이면 제목을 찍지 않는다
    sources: tuple[Source, ...]


@dataclass(frozen=True)
class Kind:
    title: str
    basis: str  # 근거가 되는 공식 서식
    groups: tuple[Group, ...]
    texts: dict[str, str]
    text_labels: dict[str, str]


KINDS: dict[str, Kind] = {
    "ledger": Kind(
        title="상담관리대장",
        basis="「2025 위(Wee) 클래스 및 센터 운영 가이드」 p.80",
        groups=(
            Group(
                "columns",
                None,
                (
                    Source("no", "연번"),
                    Source("when", "상담 일시"),
                    Source("title", "NEIS 상담현황 상담제목"),
                    Source("seat", "(학교)-학년-반", over="내담자"),
                    Source("name", "성명", over="내담자"),
                    Source("group", "중분류", over="상담주제"),
                    Source("neis_type", "상담구분", over="상담주제"),
                    Source("opinion", "상담의견"),
                    Source("plan", "조치계획"),
                    Source("target", "상담대상", show=False),
                    Source("method", "상담방법", show=False),
                    Source("minutes", "상담 시간(분)", show=False),
                    Source("case_no", "상담 고유번호", show=False),
                ),
            ),
        ),
        texts={},
        text_labels={},
    ),
    "record": Kind(
        title="학생 상담 기록",
        basis="「2025 위(Wee) 클래스 및 센터 운영 가이드」 p.130 [서식 4]",
        groups=(
            Group(
                "session",
                None,
                (
                    Source("session_no", "상담회기"),
                    Source("held_at", "상담일시"),
                    Source("method", "상담방법"),
                    Source("target", "상담대상"),
                    Source("group", "상담유형"),
                    Source("neis_type", "상담영역"),
                    Source("topic", "상담주제", wide=True),
                    Source("content", "상담내용", wide=True),
                    Source("next_plan", "향후계획", wide=True),
                    Source("author", "작성자", wide=True),
                    Source("minutes", "상담 시간(분)", show=False),
                ),
            ),
        ),
        texts={},
        text_labels={},
    ),
    "certificate": Kind(
        title="상담 사실 확인서",
        basis="17개 시도교육청 「가정형 위(Wee)센터 매뉴얼」 [2-Ⅱ-8]",
        groups=(
            Group(
                "person",
                "1. 인적 사항",
                (
                    Source("name", "성명"),
                    Source("gender", "성별"),
                    Source("school", "학교"),
                    Source("seat", "학년/반"),
                    Source("birth_date", "생년월일", show=False),
                ),
            ),
            Group(
                "content",
                "2. 상담 확인 내용",
                (
                    Source("request", "상담 확인서 요청 관련 기관 및 문서 번호"),
                    Source("sessions", "상담 일시"),
                    Source("place", "상담기관 및 상담장소"),
                    Source("summary", "주요상담내용"),
                    Source("note", "참고사항"),
                    Source("counts", "상담 횟수", show=False),
                ),
            ),
        ),
        texts={"confirm": "위와 같이 상담하였음을 확인합니다.", "signer": "확인자", "head": "학교장"},
        text_labels={"confirm": "확인 문장", "signer": "확인자", "head": "학교장"},
    ),
}
MAX_FIELDS = 24


def default_spec(kind: str) -> dict:
    """기본 양식."""
    one = KINDS[kind]
    return {
        "title": one.title,
        "groups": [
            {
                "key": group.key,
                "label": group.label,
                "fields": [{"source": s.key, "label": s.label, "show": s.show, "over": s.over} for s in group.sources],
            }
            for group in one.groups
        ],
        "texts": dict(one.texts),
    }


def sources_of(kind: str) -> dict[str, dict]:
    """양식을 고칠 때 고를 수 있는 자료 항목."""
    return {
        s.key: {"label": s.label, "group": group.key, "wide": s.wide}
        for group in KINDS[kind].groups
        for s in group.sources
    }


def check_spec(kind: str, spec: dict) -> dict:
    """양식이 문서에 맞는지 확인한다. 맞지 않으면 ValueError."""
    one = KINDS[kind]
    groups = spec.get("groups") or []
    if [group.get("key") for group in groups] != [group.key for group in one.groups]:
        raise ValueError("양식 구분이 맞지 않습니다. 새로고침 후 다시 시도해 주세요.")
    shown = 0
    out_groups = []
    for group, given in zip(one.groups, groups):
        allowed = {s.key for s in group.sources}
        seen: set[str] = set()
        fields = []
        for field in given.get("fields") or []:
            source = field.get("source")
            if source is not None:
                if source not in allowed:
                    raise ValueError(f"이 문서에 없는 항목입니다: {source}")
                if source in seen:
                    raise ValueError(f"같은 항목이 두 번 있습니다: {field.get('label')}")
                seen.add(source)
            over = ((field.get("over") or "").strip() or None) if kind == "ledger" else None
            fields.append(
                {"source": source, "label": field["label"], "show": bool(field.get("show", True)), "over": over}
            )
            shown += fields[-1]["show"]
        if len(fields) > MAX_FIELDS:
            raise ValueError(f"항목은 {MAX_FIELDS}개까지입니다.")
        label = (given.get("label") or "").strip() if group.label is not None else None
        if group.label is not None and not label:
            raise ValueError("구분명을 입력해 주세요.")
        out_groups.append({"key": group.key, "label": label, "fields": fields})
    if shown == 0:
        raise ValueError("표시 항목이 하나는 있어야 합니다.")
    texts = dict(one.texts)
    for key, value in (spec.get("texts") or {}).items():
        if key not in texts:
            raise ValueError(f"이 문서에 없는 문구입니다: {key}")
        texts[key] = value
    return {"title": spec["title"], "groups": out_groups, "texts": texts}


def load_spec(db: Session, kind: str) -> tuple[dict, FormTemplate | None]:
    """저장한 양식. 없으면 기본 양식."""
    saved = db.query(FormTemplate).filter(FormTemplate.kind == kind).one_or_none()
    if saved is None:
        return default_spec(kind), None
    return json.loads(saved.spec), saved


def form_out(db: Session, kind: str) -> dict:
    """화면에 보낼 양식과 편집에 필요한 설명."""
    spec, saved = load_spec(db, kind)
    return {
        "kind": kind,
        "spec": spec,
        "is_default": saved is None,
        "basis": KINDS[kind].basis,
        "updated_at": saved.updated_at if saved is not None else None,
        "updated_by": saved.editor.name if saved is not None and saved.editor is not None else None,
        "sources": sources_of(kind),
        "text_labels": dict(KINDS[kind].text_labels),
    }


def save_spec(db: Session, kind: str, spec: dict, counselor: Counselor) -> FormTemplate | None:
    """양식을 저장한다. 기본 양식과 같으면 저장한 것을 지운다."""
    if spec == default_spec(kind):
        reset_spec(db, kind)
        return None
    saved = db.query(FormTemplate).filter(FormTemplate.kind == kind).one_or_none()
    if saved is None:
        saved = FormTemplate(kind=kind)
        db.add(saved)
    saved.spec = json.dumps(spec, ensure_ascii=False)
    saved.updated_by = counselor.id
    saved.updated_at = now_kst()
    return saved


def reset_spec(db: Session, kind: str) -> bool:
    """기본 양식으로 되돌린다."""
    return db.query(FormTemplate).filter(FormTemplate.kind == kind).delete() > 0
