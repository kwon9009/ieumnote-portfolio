# test_bundle.py : 윈도 설치 묶음이 서버가 읽는 자료 폴더를 담는가 (F25-d)
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_windows_bundle_copies_the_data_folder():
    """서버는 backend/data에서 기본 제공 검사, 나이스 분류 목록, 공휴일 표를 읽는다(services의 parents[2] / "data").
    묶음 스크립트가 그 폴더를 넣지 않으면 설치한 PC에서 서버가 서지 않는다: 시작할 때 검사 정의를 읽지 못한다.
    data를 읽는 파일이 새로 생기면 이 테스트가 멈춘다. 그때 묶음 스크립트의 확인 목록에 그 파일을 더한다"""
    script = (ROOT / "deploy" / "windows" / "build_release.ps1").read_text(encoding="utf-8-sig")
    assert 'foreach ($name in @("app", "alembic", "data"))' in script
    readers = {path.name for path in (ROOT / "backend" / "app").rglob("*.py") if 'parents[2] / "data"' in path.read_text(encoding="utf-8")}
    assert readers == {"builtin_assessments.py", "neis.py", "holidays.py"}
    for need in ("backend\\data\\assessments\\phq_a.json", "backend\\data\\neis_types.json", "backend\\data\\holidays.json"):
        assert f'"{need}"' in script
        assert (ROOT / need.replace("\\", "/")).is_file()
