"""AI 도우미. 상담일지 초안과 축어록 요약의 프롬프트를 만들고 결과를 정리한다.

- 등록된 학생과 보호자의 이름은 '학생', '보호자'로 바꿔서 넘긴다. 친구나 담임의 이름은 가리지 못한다.
- 초안에는 이번 메모와 확정한 축어록만 쓴다. 지난 기록을 함께 넘기면 그 내용을 이번 상담처럼 적는 일이 있었다.
- '다음 계획'은 모델이 지어내기 쉬워서 쓰지 않게 한다.
- 긴 축어록은 한 번에 넣으면 앞부분이 빠지기 쉬워, 나눠서 정리한 뒤 합친다.
- 진단명이 섞이면 지우지 않고 경고를 붙인다.
"""

import re
import time

from ..models import Student, Transcript
from . import llm

MEMO_MIN = 10  # 메모가 이보다 짧으면 내용을 지어내기 쉬워 초안을 만들지 않는다
CHUNK_CHARS = 3_000  # 긴 축어록을 나누는 크기(약 10분 분량)
WHOLE_LIMIT = 4_500  # 이 길이까지는 나누지 않는다
TRANSCRIPT_CHARS = 60_000  # 약 2시간 분량
SPEAKER_TEXT = {"counselor": "상담사", "student": "학생", "other": "그 밖"}
KIND_TEXT = {"student": "학생", "guardian": "보호자", "teacher": "담임/교사", "other": "기타"}
# 진단명만 찾는다. '우울증상'처럼 증상을 적은 말은 제외한다
_DIAGNOSIS = (
    ("우울증", r"우울증(?!상)"),
    ("우울장애", r"우울\s?장애"),
    ("불안증", r"불안증(?!상)"),
    ("불안장애", r"불안\s?장애"),
    ("강박증", r"강박증(?!상)"),
    ("강박장애", r"강박\s?장애"),
    ("공황장애", r"공황\s?(장애|증)"),
    ("ADHD", r"ADHD"),
    ("주의력결핍", r"주의력\s?결핍"),
    ("과잉행동장애", r"과잉행동\s?장애"),
    ("조현병", r"조현병"),
    ("양극성장애", r"양극성"),
    ("조울증", r"조울증"),
    ("자폐", r"자폐"),
    ("섭식장애", r"섭식\s?장애"),
    ("거식증", r"거식증"),
    ("폭식증", r"폭식증"),
    ("PTSD", r"PTSD|외상\s?후\s?스트레스"),
    ("성격장애", r"성격\s?장애"),
    ("품행장애", r"품행\s?장애"),
    ("적대적 반항장애", r"적대적\s?반항"),
    ("지적장애", r"지적\s?장애"),
    ("학습장애", r"학습\s?장애"),
    ("틱장애", r"틱\s?장애|뚜렛"),
    ("진단", r"진단"),
)
_DIAGNOSIS_RE = [(label, re.compile(pattern)) for label, pattern in _DIAGNOSIS]
# 이름을 바꾸면 조사도 받침에 맞춘다. '하루가'는 '학생이'가 된다
_PARTICLE_RE = "(이가|이는|이도|이랑|이를|이한테|에게|한테|가|이|는|은|을|를|와|과|의|도|랑|야|아)"
_AFTER_BATCHIM = {"가": "이", "는": "은", "를": "을", "와": "과", "랑": "이랑", "야": "", "아": ""}
_AFTER_OPEN = {
    "이": "가",
    "은": "는",
    "을": "를",
    "과": "와",
    "이랑": "랑",
    "야": "",
    "아": "",
    "이가": "가",
    "이는": "는",
    "이도": "도",
    "이를": "를",
    "이한테": "한테",
}

# 작은 모델(4B)에 맞춰 짧은 긍정문으로 쓰고 예시를 하나 보여 준다. 금지할 말투를 적으면 오히려 그 말투가 나왔다
DRAFT_SYSTEM = """당신은 학교 상담사의 기록 작성을 돕는 보조입니다. 상담사가 적은 이번 회기 메모(와 축어록)를 상담일지 초안으로 정리합니다.
지키는 것:
- 메모와 축어록에 있는 내용만 씁니다. 추측, 해석, 조언, 계획, 진단명(우울증, ADHD 등)은 쓰지 않습니다.
- 학생이 말한 것은 "…라고 함", "…라고 말함"으로 씁니다. 메모에서 학생이 말했다고 적히지 않은 문장(상담사가 보거나 담임이나 보호자에게 들은 것)은 "…이 관찰됨", "…로 보임", "담임에 따르면 …"으로 씁니다. 상담사의 판단을 학생의 말로 바꾸지 않습니다.
- 이름은 쓰지 않습니다. '학생', '보호자', '담임'이라고 부릅니다.
- 메모 문장을 그대로 옮기지 말고 한 문단(3~6문장)으로 정리합니다. 문장 끝은 '…함', '…됨', '…했다' 같은 기록체로 합니다.
- 답은 '상세 일지:'로 시작하고 '간결 일지:'(이름 없이 60자 이내 한 문장)로 끝냅니다. 다른 말은 쓰지 않습니다.

예시 메모: 잠을 잘 못 잔다고 함. 수업 중 엎드림(담임 말). 친구랑 멀어졌다고. 표정 어두움.
예시 답:
상세 일지:
학생은 최근 잠을 잘 자지 못한다고 말함. 담임에 따르면 수업 중 엎드려 있는 일이 늘었다고 함. 친구와 멀어졌다고 말했으며, 이야기하는 동안 표정이 어두운 모습이 관찰됨.
간결 일지:
수면과 교우관계 어려움 관련 개인상담"""

SUMMARY_SYSTEM = """당신은 학교 상담사의 수퍼비전 준비를 돕는 보조입니다. 확정한 축어록(또는 구간별 정리)을 요약합니다.
지키는 것:
- 축어록에 있는 내용만 씁니다. 추측, 해석, 조언, 진단명은 쓰지 않습니다.
- 학생이 말한 것과 상담사가 한 것을 구분합니다. 학생은 "…라고 함", 상담사는 "…을 물음", "…을 반영함"처럼 씁니다.
- 이름은 쓰지 않습니다. '학생', '보호자', '담임'이라고 부릅니다.
- 기록체('…함', '…했다')로, 표제마다 1~3문장씩 씁니다.
- 답은 아래 네 표제만 씁니다. 다른 말은 쓰지 않습니다.
주요 호소:
회기 흐름:
상담사 반응:
다음 회기에 볼 것:
(축어록에서 이어 볼 주제만)"""

CHUNK_SYSTEM = """당신은 학교 상담사의 보조입니다. 아래는 긴 상담 축어록의 한 구간입니다. 이 구간에서 학생이 말한 것과 상담사가 한 것을 순서대로 3~6문장으로 정리합니다.
지키는 것:
- 축어록에 있는 내용만 씁니다. 추측, 해석, 조언, 진단명은 쓰지 않습니다.
- 학생은 "…라고 함", 상담사는 "…을 물음", "…을 반영함"처럼 구분해 씁니다. 이름은 쓰지 않습니다.
- 표제 없이 문장만 씁니다."""


def _replace_name(text: str, name: str, word: str, *, particle_required: bool) -> str:
    """이름과 뒤에 붙은 조사를 바꾼다. particle_required면 조사가 붙은 경우만 바꾼다."""
    table = _AFTER_BATCHIM if word == "학생" else _AFTER_OPEN

    def swap(found: re.Match) -> str:
        particle = found.group(1) or ""
        return word + table.get(particle, particle)

    if particle_required:
        return re.sub(re.escape(name) + _PARTICLE_RE + r"(?![가-힣])", swap, text)
    return re.sub(re.escape(name) + _PARTICLE_RE + "?", swap, text)


def mask_names(text: str, student_name: str | None, guardian_names: list[str] = ()) -> str:
    """등록된 학생과 보호자의 이름을 가린다.

    성을 뺀 이름은 조사가 붙은 경우만 바꾼다. '하루 종일' 같은 말은 그대로 두기 위해서다.
    """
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
    """글에 들어 있는 진단명(나온 순서, 중복 없이)."""
    found: list[tuple[int, str]] = []
    for label, pattern in _DIAGNOSIS_RE:
        match = pattern.search(text)
        if match:
            found.append((match.start(), label))
    return [label for _, label in sorted(found)]


def guardian_names(student: Student) -> list[str]:
    return [str(row.get("name") or "") for row in (student.guardians or []) if isinstance(row, dict)]


def utterance_lines(transcript: Transcript, student: Student, guardians: list[str]) -> list[str]:
    lines, total = [], 0
    for row in transcript.segments or []:
        speaker = SPEAKER_TEXT.get(row.get("speaker") or "", "발화자 미정")
        line = f"{speaker}: {mask_names(row.get('text') or '', student.name, guardians)}"
        total += len(line) + 1
        if total > TRANSCRIPT_CHARS:
            break
        lines.append(line)
    return lines


def split_chunks(lines: list[str], limit: int = CHUNK_CHARS) -> list[str]:
    """발화를 limit 글자 안팎으로 묶는다. 발화 중간에서는 자르지 않는다."""
    text = "\n".join(lines)
    if len(text) <= WHOLE_LIMIT:
        return [text] if text else []
    chunks, current, size = [], [], 0
    for line in lines:
        if current and size + len(line) + 1 > limit:
            chunks.append("\n".join(current))
            current, size = [], 0
        current.append(line)
        size += len(line) + 1
    if current:
        chunks.append("\n".join(current))
    return chunks


def head_line(student: Student, session: int | None, kind: str, neis_type: str | None = None) -> str:
    head = f"학생: {student.display_code} ({student.grade}학년)"
    if session is not None:
        head += f", {session}회기"
    head += f", 관계: {KIND_TEXT.get(kind, kind)}"
    if neis_type:
        head += f", 상담구분: {neis_type}"
    return head


def condense_transcript(transcript: Transcript, student: Student, guardians: list[str]) -> tuple[str, str, int]:
    """모델에 넘길 축어록. (글, 제목, 구간 수)를 돌려준다. 길면 구간마다 정리해 이어 붙인다."""
    chunks = split_chunks(utterance_lines(transcript, student, guardians))
    if len(chunks) <= 1:
        return (chunks[0] if chunks else ""), "축어록", len(chunks)
    pieces = []
    for number, chunk in enumerate(chunks, start=1):
        pieces.append(
            f"구간 {number}: "
            + llm.complete(CHUNK_SYSTEM, f"구간 {number}/{len(chunks)}\n\n{chunk}", max_tokens=400)
            .replace("\n", " ")
            .strip()
        )
    return "\n".join(pieces), "축어록 구간 정리(순서대로)", len(chunks)


def build_draft(
    *,
    student: Student,
    memo: str,
    kind: str,
    neis_type: str | None,
    session: int | None,
    transcript_text: str | None = None,
    transcript_label: str = "축어록",
) -> tuple[str, str]:
    """초안을 만들 프롬프트(system, user)."""
    guardians = guardian_names(student)
    parts = [head_line(student, session, kind, neis_type)]
    memo = mask_names(memo.strip(), student.name, guardians)
    if memo:
        parts.append("이번 회기 메모(상담사가 적음):\n" + memo)
    if transcript_text:
        parts.append(f"이번 회기 {transcript_label}(확정):\n" + transcript_text)
    return DRAFT_SYSTEM, "\n\n".join(parts)


def build_summary(
    *, student: Student, session: int | None, kind: str, transcript_text: str, transcript_label: str = "축어록"
) -> tuple[str, str]:
    return SUMMARY_SYSTEM, head_line(student, session, kind) + f"\n\n{transcript_label}:\n" + transcript_text


# '다음 계획'은 모델이 써도 버린다
_LABELS = {
    "content": ("상세 일지", "상세일지"),
    "dropped": ("다음 계획", "다음계획"),
    "neis_line": ("간결 일지", "간결일지", "나이스용 간결 일지", "나이스 한 줄"),
}
_LABEL_RE = {
    key: re.compile("^(?:" + "|".join(re.escape(label) for label in labels) + r")\s*(?:[:：]|$)\s*(.*)$")
    for key, labels in _LABELS.items()
}


def parse_draft(text: str) -> dict:
    """모델의 답을 항목별로 나눈다. 제목이 없으면 전부 상세 일지로 본다."""
    buckets: dict[str, list[str]] = {"content": [], "dropped": [], "neis_line": []}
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
                buckets[current].append(rest)
            continue
        if current is not None:
            buckets[current].append(line)  # 빈 줄은 문단을 나누는 데 쓴다
    content = _paragraphs(buckets["content"]) if buckets["content"] else text.strip()
    neis_line = " ".join(line for line in buckets["neis_line"] if line)[:200]
    return {"content": content, "neis_line": neis_line}


def _paragraphs(lines: list[str]) -> str:
    paragraphs, current = [], []
    for line in lines:
        if line:
            current.append(line)
        elif current:
            paragraphs.append(" ".join(current))
            current = []
    if current:
        paragraphs.append(" ".join(current))
    return "\n".join(paragraphs)


def warnings_for(*texts: str) -> list[str]:
    words: list[str] = []
    for text in texts:
        for word in diagnosis_words(text):
            if word not in words:
                words.append(word)
    return [f"진단 표현이 섞여 있습니다. 관찰한 행동과 학생의 말로 수정해 주세요: {', '.join(words)}"] if words else []


def draft(
    *, student: Student, memo: str, kind: str, neis_type: str | None, session: int | None, transcript: Transcript | None
) -> dict:
    """일지 초안을 만든다."""
    with llm.working():
        started = time.monotonic()
        sources = ["이번 회기 메모"] if memo.strip() else []
        transcript_text, label = None, "축어록"
        if transcript is not None and transcript.status == "confirmed" and transcript.segments:
            transcript_text, label, chunks = condense_transcript(transcript, student, guardian_names(student))
            sources.append(
                f"확정한 축어록 {len(transcript.segments)}줄" + (f"({chunks}구간으로 나눠 정리)" if chunks > 1 else "")
            )
        system, user = build_draft(
            student=student,
            memo=memo,
            kind=kind,
            neis_type=neis_type,
            session=session,
            transcript_text=transcript_text,
            transcript_label=label,
        )
        parsed = parse_draft(llm.complete(system, user, max_tokens=700))
        return {
            **parsed,
            "sources": sources,
            "warnings": warnings_for(parsed["content"], parsed["neis_line"]),
            "model": llm.model_name(),
            "seconds": round(time.monotonic() - started, 1),
        }


def summary(*, student: Student, transcript: Transcript, session: int | None, kind: str) -> dict:
    """확정한 축어록을 요약한다."""
    with llm.working():
        started = time.monotonic()
        text, label, chunks = condense_transcript(transcript, student, guardian_names(student))
        system, user = build_summary(
            student=student, session=session, kind=kind, transcript_text=text, transcript_label=label
        )
        result = llm.complete(system, user, max_tokens=700).strip()
        sources = [
            f"확정한 축어록 {len(transcript.segments or [])}줄"
            + (f"({chunks}구간으로 나눠 요약)" if chunks > 1 else "")
        ]
        return {
            "summary": result,
            "sources": sources,
            "warnings": warnings_for(result),
            "model": llm.model_name(),
            "seconds": round(time.monotonic() - started, 1),
        }
