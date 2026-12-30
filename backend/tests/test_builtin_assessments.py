import json
import re
import shutil

import pytest

from app.models import Assessment, Counselor
from app.services.builtin_assessments import ASSESSMENTS_DIR, sync_builtin_assessments
from app.services.scoring import DefinitionError

ALL_IDS = sorted(path.stem for path in ASSESSMENTS_DIR.glob("*.json"))


def load(directory, assessment_id: str) -> dict:
    return json.loads((directory / f"{assessment_id}.json").read_text(encoding="utf-8"))


def save(directory, definition: dict) -> None:
    (directory / f"{definition['id']}.json").write_text(
        json.dumps(definition, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def statuses(db) -> dict[str, str]:
    """{검사 id: 상태}"""
    return {assessment.id: assessment.status for assessment in db.query(Assessment)}


def counselor_id(db) -> int:
    return db.query(Counselor).filter(Counselor.email == "test@school.kr").one().id


@pytest.fixture
def copied_dir(tmp_path):
    """data/assessments를 복사한 임시 폴더."""
    directory = tmp_path / "assessments"
    shutil.copytree(ASSESSMENTS_DIR, directory)
    return directory


def test_every_definition_file_becomes_a_builtin_assessment(db):
    ids = sync_builtin_assessments(db)
    db.commit()

    assert ids == ALL_IDS
    assert sorted(statuses(db)) == ALL_IDS
    for assessment_id in ALL_IDS:
        row, definition = db.get(Assessment, assessment_id), load(ASSESSMENTS_DIR, assessment_id)
        assert row.definition == definition
        assert (row.name, row.version, row.license_note) == (
            definition["name"],
            definition["version"],
            definition["license_note"],
        )
        assert (row.owner_id, row.visibility, row.status) == (None, "builtin", "active")
        assert row.license_confirmed == definition["license_confirmed"]


def test_running_again_updates_instead_of_adding(db):
    sync_builtin_assessments(db)
    db.commit()
    sync_builtin_assessments(db)
    db.commit()

    assert statuses(db) == dict.fromkeys(ALL_IDS, "active")


def test_edited_file_updates_the_row(db, copied_dir):
    sync_builtin_assessments(db, copied_dir)
    db.commit()
    phq_a = load(copied_dir, "phq_a")
    phq_a["version"] = "0.2-draft"
    phq_a["items"][0]["text"] = "고친 문항"
    save(copied_dir, phq_a)

    sync_builtin_assessments(db, copied_dir)
    db.commit()

    row = db.get(Assessment, "phq_a")
    assert (row.version, row.definition["items"][0]["text"]) == ("0.2-draft", "고친 문항")


@pytest.mark.parametrize(
    ("value", "confirmed"),
    [
        (True, True),
        (False, False),
        ("false", False),
    ],
)
def test_license_is_confirmed_only_by_an_exact_true(db, copied_dir, value, confirmed):
    phq_a = load(copied_dir, "phq_a")
    phq_a["license_confirmed"] = value
    save(copied_dir, phq_a)

    sync_builtin_assessments(db, copied_dir)
    db.commit()

    assert db.get(Assessment, "phq_a").license_confirmed is confirmed


def test_removed_file_retires_the_assessment(db, copied_dir):
    db.add(
        Assessment(
            id="my_scale",
            name="상담사 등록 검사",
            definition={},
            version="1",
            owner_id=counselor_id(db),
            visibility="private",
        )
    )
    sync_builtin_assessments(db, copied_dir)
    db.commit()
    gad_7_text = (copied_dir / "gad_7.json").read_text(encoding="utf-8")

    (copied_dir / "gad_7.json").unlink()
    sync_builtin_assessments(db, copied_dir)
    db.commit()
    status = statuses(db)
    assert (status["gad_7"], status["phq_a"], status["my_scale"]) == ("retired", "active", "active")

    (copied_dir / "gad_7.json").write_text(gad_7_text, encoding="utf-8")
    sync_builtin_assessments(db, copied_dir)
    db.commit()
    assert statuses(db)["gad_7"] == "active"


def _add_stray_comma(directory):
    path = directory / "phq_a.json"
    path.write_text(path.read_text(encoding="utf-8") + ",", encoding="utf-8")


def _rename_file(directory):
    (directory / "phq_a.json").rename(directory / "phq.json")


def _leave_band_gap(directory):
    phq_a = load(directory, "phq_a")
    phq_a["scoring"]["bands"][1]["min"] = 6
    save(directory, phq_a)


def _remove_all_files(directory):
    for path in directory.glob("*.json"):
        path.unlink()


@pytest.mark.parametrize(
    ("break_files", "message"),
    [
        (_add_stray_comma, "phq_a.json: JSON 형식 오류"),
        (_rename_file, "phq.json: 파일 이름과 id가 다름"),
        (_leave_band_gap, "phq_a: 구간이 끊기거나 겹침"),
        (_remove_all_files, "검사 정의 파일이 없음"),
    ],
)
def test_broken_files_stop_before_touching_the_db(db, copied_dir, break_files, message):
    break_files(copied_dir)

    with pytest.raises(DefinitionError, match=re.escape(message)):
        sync_builtin_assessments(db, copied_dir)

    assert db.query(Assessment).count() == 0


def test_counselor_assessment_with_the_same_id_is_not_overwritten(db):
    db.add(
        Assessment(
            id="phq_a",
            name="상담사가 고친 PHQ-A",
            definition={},
            version="1",
            owner_id=counselor_id(db),
            visibility="private",
        )
    )
    db.commit()

    with pytest.raises(DefinitionError, match="phq_a: 상담사가 등록한 검사와 id가 겹침"):
        sync_builtin_assessments(db)
    db.rollback()

    assert db.query(Assessment).count() == 1
    assert db.get(Assessment, "phq_a").name == "상담사가 고친 PHQ-A"
