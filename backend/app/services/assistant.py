"""AI 도우미 (F13, 결정 83): 일지 초안과 축어록 요약. 모델은 services/llm(이 PC의 Ollama), 여기는 프롬프트 · 이름 가리기 · 결과 읽기 · 진단 표현 검사.

지키는 것(결정 21):
- 모델에 보내는 글엔 학생 이름이 없다 — 자리(2-1-07)와 회기 번호뿐이고, 상담사가 적은 메모 · 지난 기록 · 축어록에 섞인 학생 · 보호자 이름은 mask_names가 '학생' · '보호자'로 바꾼다.
  (한계: 등록된 이름만 가린다. 발화에 나온 다른 이름 — 친구 · 담임 — 은 그대로 간다. 로컬 모델이라 PC 밖으로는 안 나가지만, 초안에 다른 이름이 섞이면 상담사가 지운다)
- 모델은 새 사실을 만들지 않고 상담사의 메모 · 기록만 글로 정리한다 — 메모가 없으면 초안을 만들지 않는다(422). 초안은 상담사가 검토해 넣기 전엔 어디에도 저장되지 않는다.
  '다음 계획'은 모델이 쓰지 않는다(2026-11-05 실측에서 메모에 없는 계획을 지어냈다) — 상담사 몫. 초안은 상세 일지와 나이스용 간결 일지 둘뿐.
- 진단 표현(우울증 · ADHD …)은 프롬프트로 막고, 그래도 섞이면 warnings에 낱말을 실어 화면이 '고쳐 주세요'를 보인다 — 지우지는 않는다(상담사가 본다).
- 축어록은 확정(confirmed)한 것만 인용한다.
프롬프트는 4B 모델에 맞춰 짧고 긍정문으로(금지 말투를 늘어놓으면 오히려 그 말투가 나온다 — 실측), 표제 두 줄과 어미 예시를 준다."""
import re
from datetime import datetime

from ..models import SessionNote, Student, Transcript
from . import llm

MEMO_MIN = 10   # 이보다 짧은 메모론 초안을 만들지 않는다 — 모델이 지어내게 된다
HISTORY_NOTES = 3   # 지난 회기 기록은 최근 셋까지
HISTORY_CHARS = 600   # 기록 하나에 보내는 글자 상한
TRANSCRIPT_CHARS = 14_000   # 축어록 발화 전체 상한(40분 회기가 1만 자쯤)
# 진단 · 병명 낱말 — 교내 상담은 선별 · 지원이지 진단이 아니다. 초안에 섞이면 warnings로 알린다
DIAGNOSIS_WORDS = ("우울증", "우울장애", "불안장애", "공황장애", "ADHD", "주의력결핍", "과잉행동장애", "조현병", "양극성", "조울증", "자폐", "섭식장애", "거식증", "폭식증",
                   "강박장애", "PTSD", "외상후", "성격장애", "품행장애", "적대적 반항", "지적장애", "학습장애", "틱장애", "뚜렛", "진단")
SPEAKER_TEXT = {"counselor": "상담사", "student": "학생", "other": "그 밖"}
KIND_TEXT = {"student": "학생", "guardian": "보호자", "teacher": "담임 · 교사", "other": "기타"}
# 이름을 '학생' · '보호자'로 바꾸면 뒤의 조사가 받침에 맞지 않게 된다('하루가' → '학생가') — 받침 있는 '학생'(ㅇ) · 없는 '보호자'에 맞춰 조사를 고친다
_PARTICLE_RE = "(이가|이는|이도|이랑|이를|이한테|에게|한테|가|이|는|은|을|를|와|과|의|도|랑|야|아)"
_AFTER_BATCHIM = {"가": "이", "는": "은", "를": "을", "와": "과", "랑": "이랑", "야": "", "아": ""}
_AFTER_OPEN = {"이": "가", "은": "는", "을": "를", "과": "와", "이랑": "랑", "야": "", "아": "", "이가": "가", "이는": "는", "이도": "도", "이를": "를", "이한테": "한테"}

DRAFT_SYSTEM = """당신은 학교 상담사의 기록 작성을 돕는 보조입니다. 상담사가 적은 메모와 지난 기록, 축어록만을 바탕으로 상담일지 초안을 씁니다.
규칙:
- 메모와 기록에 있는 것만 씁니다. 추측, 해석, 조언, 평가, 계획은 덧붙이지 않습니다.
- 진단명이나 병명(우울증, ADHD 등)을 쓰지 않습니다. 관찰된 행동과 학생이 한 말로만 적습니다.
- 학생, 보호자, 교사의 이름을 쓰지 않습니다. '학생', '보호자', '담임'이라고 부릅니다.
- 상담 기록체로 씁니다. 모든 문장은 '…했다.' 또는 '…함.'으로 끝냅니다. 예: "학생이 새벽에 자주 깬다고 말했다." "보호자에게는 말하지 않았다고 함."
- 답은 아래 두 표제로만 씁니다. 첫 줄은 반드시 '상세 일지:'이고, 그 밖의 말(인사, 설명)은 쓰지 않습니다.
상세 일지:
(4~7문장)
간결 일지:
(60자 이내 한 문장, 이름 없이)"""

SUMMARY_SYSTEM = """당신은 학교 상담사의 수퍼비전 준비를 돕는 보조입니다. 아래 축어록만을 바탕으로 회기를 요약합니다.
규칙:
- 축어록에 있는 것만 씁니다. 추측, 해석, 조언, 평가는 덧붙이지 않습니다.
- 진단명이나 병명(우울증, ADHD 등)을 쓰지 않습니다. 학생이 한 말과 상담사의 반응을 그대로 정리합니다.
- 학생, 보호자, 교사의 이름을 쓰지 않습니다. '학생', '보호자', '담임'이라고 부릅니다.
- 상담 기록체로 씁니다. 모든 문장은 '…했다.' 또는 '…함.'으로 끝냅니다. 예: "새벽에 자주 깬다고 말했다." "상담사는 말하지 않은 이유를 물었다."
- 답은 아래 네 표제로만, 전체 10문장 안쪽으로 씁니다. 첫 줄은 반드시 '주요 호소:'이고, 그 밖의 말은 쓰지 않습니다.
주요 호소:
(2~3문장)
회기 흐름:
(2~3문장)
상담사 반응:
(1~2문장 — 반영, 질문, 명료화 등 무엇을 했는가)
다음 회기에 볼 것:
(1~2문장 — 축어록에서 이어 볼 주제만)"""


def _replace_name(text: str, name: str, word: str, *, particle_required: bool) -> str:
    """name(+조사)을 word(+맞춘 조사)로. particle_required면 조사가 붙은 꼴만(성 뺀 이름 — '하루 종일'은 그대로)"""
    table = _AFTER_BATCHIM if word == "학생" else _AFTER_OPEN

    def swap(found: re.Match) -> str:
        particle = found.group(1) or ""
        return word + table.get(particle, particle)
    if particle_required:
        return re.sub(re.escape(name) + _PARTICLE_RE + r"(?![가-힣])", swap, text)
    return re.sub(re.escape(name) + _PARTICLE_RE + "?", swap, text)


def mask_names(text: str, student_name: str | None, guardian_names: list[str] = ()) -> str:
    """등록된 학생 · 보호자 이름을 '학생' · '보호자'로(조사는 받침에 맞춰). 성을 뺀 이름('하루')은 조사가 붙은 꼴('하루가' · '하루야')만 — '하루 종일'은 그대로."""
    if not text:
        return text
    for name in guardian_names:
        if name and len(name) >= 2:
            text = _replace_name(text, name, "보호자", particle_required=False)
    if student_name and len(student_name) >= 2:
        text = _replace_name(text, student_name, "학생", particle_required=False)
        if len(student_name) >= 3:
            text = _replace_name(text, student_name[1:], "학생", particle_required=True)
    return text


def diagnosis_words(text: str) -> list[str]:
    """글에 섞인 진단 낱말들(중복 없이, 나온 순서)"""
    found: list[str] = []
    for word in DIAGNOSIS_WORDS:
        if word in text and word not in found:
            found.append(word)
    return found


def _date(value: datetime) -> str:
    return f"{value.month}월 {value.day}일"


def guardian_names(student: Student) -> list[str]:
    return [str(row.get("name") or "") for row in (student.guardians or []) if isinstance(row, dict)]


def utterances_text(transcript: Transcript, student: Student, guardians: list[str]) -> str:
    lines = []
    for row in transcript.segments or []:
        speaker = SPEAKER_TEXT.get(row.get("speaker") or "", "발화자 미정")
        lines.append(f"{speaker}: {mask_names(row.get('text') or '', student.name, guardians)}")
    return "\n".join(lines)[:TRANSCRIPT_CHARS]


def build_draft(*, student: Student, memo: str, kind: str, neis_type: str | None, session: int | None, history: list[tuple[SessionNote, int | None]],
                transcript: Transcript | None) -> tuple[str, str, list[str]]:
    """(system, user, 근거 목록). history는 (지난 일지, 회기 번호) 최신순 — 이 회기 자신은 뺀다."""
    guardians = guardian_names(student)
    head = f"학생: {student.display_code} ({student.grade}학년)"
    if session is not None:
        head += f", {session}회기"
    head += f", 관계: {KIND_TEXT.get(kind, kind)}"
    if neis_type:
        head += f", 상담구분: {neis_type}"
    sources: list[str] = []
    parts = [head]
    memo = mask_names(memo.strip(), student.name, guardians)
    if memo:
        parts.append("이번 회기 메모(상담사가 적음):\n" + memo)
        sources.append("이번 회기 메모")
    if history:
        lines = []
        for note, number in history[:HISTORY_NOTES]:
            label = _date(note.held_at) + (f" ({number}회기)" if number is not None else f" ({KIND_TEXT.get(note.kind, note.kind)})")
            body = mask_names((note.content or "")[:HISTORY_CHARS], student.name, guardians)
            plan = mask_names(note.next_plan or "", student.name, guardians)
            lines.append(f"- {label}: {body}" + (f" / 다음 계획: {plan}" if plan else ""))
        parts.append("지난 회기 기록(최신순):\n" + "\n".join(lines))
        sources.append(f"지난 회기 기록 {min(len(history), HISTORY_NOTES)}건")
    if transcript is not None and transcript.status == "confirmed" and transcript.segments:
        parts.append("이번 회기 축어록(확정):\n" + utterances_text(transcript, student, guardians))
        sources.append(f"확정한 축어록 {len(transcript.segments)}줄")
    return DRAFT_SYSTEM, "\n\n".join(parts), sources


def build_summary(*, student: Student, transcript: Transcript, session: int | None, kind: str) -> tuple[str, str, list[str]]:
    guardians = guardian_names(student)
    head = f"학생: {student.display_code} ({student.grade}학년)" + (f", {session}회기" if session is not None else f", 관계: {KIND_TEXT.get(kind, kind)}")
    user = head + "\n\n축어록:\n" + utterances_text(transcript, student, guardians)
    return SUMMARY_SYSTEM, user, [f"확정한 축어록 {len(transcript.segments or [])}줄"]


# 표제 → 칸. '다음 계획'은 모델이 써도 버린다(상담사 몫)
_LABELS = {"content": ("상세 일지", "상세일지"), "dropped": ("다음 계획", "다음계획"), "neis_line": ("간결 일지", "간결일지", "나이스용 간결 일지", "나이스 한 줄")}
_LABEL_RE = {key: re.compile("^(?:" + "|".join(re.escape(label) for label in labels) + r")\s*(?:[:：]|$)\s*(.*)$") for key, labels in _LABELS.items()}


def parse_draft(text: str) -> dict:
    """모델 답의 표제를 칸으로 — 상세 일지 · 간결 일지. 표제는 '상세 일지:' 꼴(굵게 표시 · 띄어쓰기가 섞여도). 표제가 하나도 없으면 전부 상세 일지로."""
    out = {"content": "", "dropped": "", "neis_line": ""}
    current = None
    for raw in text.splitlines():
        line = re.sub(r"[*#]+", "", raw).strip()
        matched, rest = None, ""
        for key, pattern in _LABEL_RE.items():
            found = pattern.match(line)
            if found:
                matched, rest = key, found.group(1).strip()
                break
        if matched:
            current = matched
            if rest:
                out[current] = (out[current] + " " + rest).strip()
            continue
        if current is not None and line:
            out[current] = (out[current] + ("\n" if current == "content" and out[current] else " ") + line).strip()
    if not out["content"]:
        out["content"] = text.strip()
    return {"content": out["content"], "neis_line": out["neis_line"].replace("\n", " ")[:200]}


def warnings_for(*texts: str) -> list[str]:
    words: list[str] = []
    for text in texts:
        for word in diagnosis_words(text):
            if word not in words:
                words.append(word)
    return [f"진단 표현이 섞여 있습니다. 관찰한 행동과 학생의 말로 고쳐 주세요: {', '.join(words)}"] if words else []


def draft(**kwargs) -> dict:
    """일지 초안 한 번 — llm.generate를 부르고 칸으로 나눠 돌려준다"""
    system, user, sources = build_draft(**kwargs)
    text, seconds = llm.generate(system, user, max_tokens=700)
    parsed = parse_draft(text)
    return {**parsed, "sources": sources, "warnings": warnings_for(parsed["content"], parsed["neis_line"]), "model": llm.LLM_MODEL, "seconds": seconds}


def summary(**kwargs) -> dict:
    system, user, sources = build_summary(**kwargs)
    text, seconds = llm.generate(system, user, max_tokens=700)
    return {"summary": text.strip(), "sources": sources, "warnings": warnings_for(text), "model": llm.LLM_MODEL, "seconds": seconds}
