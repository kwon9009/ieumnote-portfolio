"""시험용으로 지어낸 면담 검사를 기본 제공 검사와 함께 둔 폴더.

먼저 묻는 질문(gate), 위험 구분 채점(category), 문항마다 다른 보기, 위기 응답 뒤에 이어서 할 면담은 채점 엔진과 화면에 있는 기능이지만,
지금 저장소의 기본 제공 검사 다섯 가지는 이 기능을 쓰지 않는다. 그래서 실제 검사가 아닌 예시(samples/sample_interview.json)로 시험한다.
PHQ-A와 PHQ-9의 9번 뒤에는 이 면담이 이어지게 적어 둔다.
"""
import atexit
import json
import shutil
import tempfile
from pathlib import Path

from app.services.builtin_assessments import ASSESSMENTS_DIR as BUILTIN_DIR

SAMPLE_FILE = Path(__file__).resolve().parent / "samples" / "sample_interview.json"


def _folder() -> Path:
    folder = Path(tempfile.mkdtemp(prefix="ieumnote-assessments-"))
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    for path in BUILTIN_DIR.glob("*.json"):
        shutil.copyfile(path, folder / path.name)
    shutil.copyfile(SAMPLE_FILE, folder / SAMPLE_FILE.name)
    for name in ("phq_a", "phq_9"):
        definition = json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))
        definition["crisis_rule"]["next_interview"] = "sample_interview"
        (folder / f"{name}.json").write_text(json.dumps(definition, ensure_ascii=False), encoding="utf-8")
    return folder


ASSESSMENTS_DIR = _folder()
