"""기본 제공 검사에 예시 면담 검사(samples/sample_interview.json)를 더한 폴더.

먼저 묻는 질문, 위험 구분 채점, 이어서 할 면담은 기본 제공 검사가 쓰지 않는 기능이라 예시로 테스트한다.
PHQ-A와 PHQ-9의 9번 뒤에 이 면담이 이어지게 해 둔다.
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
