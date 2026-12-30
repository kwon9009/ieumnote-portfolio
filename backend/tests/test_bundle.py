from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_windows_bundle_copies_the_data_folder():
    script = (ROOT / "deploy" / "windows" / "build_release.ps1").read_text(encoding="utf-8-sig")
    assert 'foreach ($name in @("app", "alembic", "data"))' in script
    readers = {
        path.name
        for path in (ROOT / "backend" / "app").rglob("*.py")
        if 'parents[2] / "data"' in path.read_text(encoding="utf-8")
    }
    assert readers == {"builtin_assessments.py", "neis.py", "holidays.py"}
    for need in (
        "backend\\data\\assessments\\phq_a.json",
        "backend\\data\\neis_types.json",
        "backend\\data\\holidays.json",
    ):
        assert f'"{need}"' in script
        assert (ROOT / need.replace("\\", "/")).is_file()
