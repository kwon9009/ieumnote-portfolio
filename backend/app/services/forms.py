"""문서 양식 (F9-b-④, 결정 77): 상담관리대장 · 학생별 상담기록 · 상담 사실 확인서의 칸을 상담사가 화면에서 고친다 — 교육청 · 학교마다 양식이 달라서(사용자 2026-11-04).

기본값은 공식 양식 그대로(결정 75): 대장은 가이드 p.80, 상담기록은 가이드 p.130 [서식 4], 확인서는 17개 시도교육청 공동 매뉴얼 [2-Ⅱ-8].
고친 양식만 form_templates 표에 문서마다 한 줄, 학교 공용(누가 언제). '기본 양식으로'는 그 줄을 지운다 — 기본과 똑같이 저장해도 지운다.
나이스 업로드 파일은 나이스가 칸을 정하므로 양식이 없다.

양식(spec)의 모양 — 화면 · 엑셀 · 저장이 같은 것을 본다:
  {"title": 문서 제목,
   "groups": [{"key": 묶음 키, "label": 묶음 제목(None = 찍지 않는다),
               "fields": [{"source": 자료 키 | None(직접 적는 빈 칸), "label": 칸 이름, "show": 보임, "over": 윗줄 묶음 이름 | None}]}],
   "texts": {문구 키: 문구}}
자료 키(SOURCES)는 문서마다 정해져 있다 — 상담사는 이름 · 순서 · 보임을 바꾸고 빈 칸을 더할 뿐, 코드가 채울 줄 모르는 칸은 만들 수 없다.
"""
import json
from dataclasses import dataclass

from sqlalchemy.orm import Session

from ..core.clock import now_kst
from ..models import Counselor, FormTemplate


@dataclass(frozen=True)
class Source:
    key: str
    label: str                 # 공식 양식의 항목 이름 — 기본값(이름을 바꾸면 편집 화면이 괄호로 보여 준다)
    show: bool = True          # 기본 양식에 보이는가(False = '더 보일 수 있는 칸')
    over: str | None = None    # 대장의 윗줄 묶음(내담자 · 상담주제)
    wide: bool = False         # 상담기록: 한 줄을 다 쓰는 칸


@dataclass(frozen=True)
class Group:
    key: str
    label: str | None          # None = 묶음 제목을 찍지 않는다(대장 · 상담기록은 묶음이 하나)
    sources: tuple[Source, ...]


@dataclass(frozen=True)
class Kind:
    title: str
    basis: str                 # 공식 근거 — 편집 화면에 보인다
    groups: tuple[Group, ...]
    texts: dict[str, str]          # 문구 키 → 기본 문구
    text_labels: dict[str, str]    # 문구 키 → 편집 화면의 이름


KINDS: dict[str, Kind] = {
    "ledger": Kind(
        title="상담관리대장", basis="「2025 위(Wee) 클래스 및 센터 운영 가이드」 p.80",
        groups=(Group("columns", None, (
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
        )),),
        texts={}, text_labels={}),
    "record": Kind(
        title="학생 상담 기록", basis="「2025 위(Wee) 클래스 및 센터 운영 가이드」 p.130 [서식 4]",
        groups=(Group("session", None, (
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
        )),),
        texts={}, text_labels={}),
    "certificate": Kind(
        title="상담 사실 확인서", basis="17개 시도교육청 「가정형 위(Wee)센터 매뉴얼」 [2-Ⅱ-8]",
        groups=(
            Group("person", "1. 인적 사항", (
                Source("name", "성명"),
                Source("gender", "성별"),
                Source("school", "학교"),
                Source("seat", "학년/반"),
                Source("birth_date", "생년월일", show=False),
            )),
            Group("content", "2. 상담 확인 내용", (
                Source("request", "상담 확인서 요청 관련 기관 및 문서 번호"),
                Source("sessions", "상담 일시"),
                Source("place", "상담기관 및 상담장소"),
                Source("summary", "주요상담내용"),
                Source("note", "참고사항"),
                Source("counts", "상담 횟수", show=False),
            )),
        ),
        texts={"confirm": "위와 같이 상담하였음을 확인합니다.", "signer": "확인자", "head": "학교장"},
        text_labels={"confirm": "확인 문장", "signer": "확인자", "head": "학교장"}),
}
MAX_FIELDS = 24


def default_spec(kind: str) -> dict:
    """공식 양식 그대로의 spec"""
    one = KINDS[kind]
    return {"title": one.title,
            "groups": [{"key": group.key, "label": group.label,
                        "fields": [{"source": s.key, "label": s.label, "show": s.show, "over": s.over} for s in group.sources]}
                       for group in one.groups],
            "texts": dict(one.texts)}


def sources_of(kind: str) -> dict[str, dict]:
    """편집 화면이 쓸 자료 항목 — 키 → {label(기본 이름), group, wide}"""
    return {s.key: {"label": s.label, "group": group.key, "wide": s.wide} for group in KINDS[kind].groups for s in group.sources}


def check_spec(kind: str, spec: dict) -> dict:
    """양식이 이 문서에 맞는지 — 묶음은 정해진 순서 그대로, 자료 키는 그 묶음의 것만 한 번씩, 보이는 칸이 하나는 있어야. 틀리면 ValueError(화면에 보일 문장).
    윗줄 묶음(over)은 대장에만 있다. 문구는 정해진 키만 — 빠진 키는 기본 문구"""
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
            fields.append({"source": source, "label": field["label"], "show": bool(field.get("show", True)), "over": over})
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
    """저장한 양식이 있으면 그것, 없으면 기본 양식"""
    saved = db.query(FormTemplate).filter(FormTemplate.kind == kind).one_or_none()
    if saved is None:
        return default_spec(kind), None
    return json.loads(saved.spec), saved


def form_out(db: Session, kind: str) -> dict:
    """화면에 주는 양식 — spec과 함께 편집 화면이 쓸 자료 칸 설명 · 문구 이름 · 공식 근거 · 누가 언제"""
    spec, saved = load_spec(db, kind)
    return {"kind": kind, "spec": spec, "is_default": saved is None, "basis": KINDS[kind].basis,
            "updated_at": saved.updated_at if saved is not None else None,
            "updated_by": saved.editor.name if saved is not None and saved.editor is not None else None,
            "sources": sources_of(kind), "text_labels": dict(KINDS[kind].text_labels)}


def save_spec(db: Session, kind: str, spec: dict, counselor: Counselor) -> FormTemplate | None:
    """고친 양식을 한 줄로(있으면 바꿔 쓴다). 기본 양식과 똑같으면 줄을 지운다(= 기본) — None"""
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
    """기본(공식) 양식으로 — 고친 줄을 지운다. 지운 줄이 있었으면 True"""
    return db.query(FormTemplate).filter(FormTemplate.kind == kind).delete() > 0
