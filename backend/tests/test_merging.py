"""갈라진 두 DB 합치기(core/merging.py). 서버를 오가며 합치는 것은 test_visitors.py에 있다."""

import shutil
import sqlite3
from contextlib import closing

import pytest

from app.core.merging import key_columns, merge, new_number, watch_rows
from app.database import Base, make_engine


@pytest.fixture
def pair(tmp_path):
    """학생 세 명과 메모가 있는 DB를 둘로 나눈 것."""
    first, second = tmp_path / "a.db", tmp_path / "b.db"
    with closing(sqlite3.connect(first)) as db:
        db.executescript("""
            CREATE TABLE students (id INTEGER PRIMARY KEY, name TEXT, seat INTEGER UNIQUE);
            CREATE TABLE memos (id INTEGER PRIMARY KEY, student_id INTEGER REFERENCES students(id) ON DELETE CASCADE, content TEXT);
            CREATE TABLE picked (session_id INTEGER, student_id INTEGER, PRIMARY KEY (session_id, student_id));
            INSERT INTO students VALUES (1, '가', 1), (2, '나', 2), (3, '다', 3);
            INSERT INTO memos VALUES (1, 1, '처음 메모');
        """)
    watch_rows(first)
    shutil.copyfile(first, second)
    return first, second


def run(file, *lines):
    with closing(sqlite3.connect(file)) as db:
        db.execute("PRAGMA foreign_keys = ON")
        for line in lines:
            db.execute(line)
        db.commit()


def rows(file, table):
    with closing(sqlite3.connect(file)) as db:
        return sorted(db.execute(f"SELECT * FROM {table}"))


def set_time(file, table, key, at):
    run(file, f"UPDATE row_times SET at = {at} WHERE name = '{table}' AND row_key = '{key}'")


def test_rows_added_on_both_sides_stay(pair):
    first, second = pair
    run(first, "INSERT INTO memos VALUES (101, 1, '왼쪽')", "INSERT INTO picked VALUES (7, 1)")
    run(second, "INSERT INTO memos VALUES (102, 2, '오른쪽')", "INSERT INTO picked VALUES (7, 2)")
    before = second.read_bytes()
    merge(first, second)
    assert [content for _, _, content in rows(first, "memos")] == ["처음 메모", "왼쪽", "오른쪽"]
    assert rows(first, "picked") == [(7, 1), (7, 2)]  # 기본 키가 두 칸인 테이블
    assert second.read_bytes() == before


@pytest.mark.parametrize("left, right, stays", [(10, 20, "오른쪽"), (20, 10, "왼쪽"), (20, 20, "왼쪽")])
def test_the_later_change_of_a_row_stays(pair, left, right, stays):
    first, second = pair
    run(first, "UPDATE students SET name = '왼쪽' WHERE id = 2")
    run(second, "UPDATE students SET name = '오른쪽' WHERE id = 2")
    set_time(first, "students", 2, left)
    set_time(second, "students", 2, right)
    merge(first, second)
    assert rows(first, "students")[1] == (2, stays, 2)


def test_a_removed_row_does_not_come_back(pair):
    first, second = pair
    run(second, "UPDATE memos SET content = '지우기 전에 고침' WHERE id = 1")
    set_time(second, "memos", 1, 10)
    run(first, "DELETE FROM memos WHERE id = 1")
    merge(first, second)
    assert rows(first, "memos") == []
    merge(second, first)
    assert rows(second, "memos") == []


def test_a_row_whose_owner_is_gone_goes_too(pair):
    """한쪽에서 학생을 지우고, 다른 쪽에서 그 학생의 메모를 고친 경우."""
    first, second = pair
    run(first, "DELETE FROM students WHERE id = 1")
    run(second, "UPDATE memos SET content = '나중에 고침' WHERE id = 1")
    set_time(first, "memos", 1, 10)
    merge(first, second)
    assert [name for _, name, _ in rows(first, "students")] == ["나", "다"]
    assert rows(first, "memos") == []


def test_a_seat_taken_on_both_sides_ends_with_one_row(pair):
    """응답이 끊겨서 다른 서버에 같은 학생을 다시 등록한 경우."""
    first, second = pair
    run(
        first,
        "INSERT INTO students VALUES (101, '라', 4)",
        "INSERT INTO memos VALUES (101, 101, '답이 끊긴 쪽의 메모')",
    )
    run(second, "INSERT INTO students VALUES (102, '라', 4)")
    merge(first, second)
    assert rows(first, "students")[3:] == [(102, "라", 4)]
    assert rows(first, "memos") == [(1, 1, "처음 메모")]
    merge(second, first)
    assert rows(second, "students") == rows(first, "students")


def test_seats_exchanged_on_one_side_come_over_whole(pair):
    first, second = pair
    run(
        second,
        "UPDATE students SET seat = 9 WHERE id = 1",
        "UPDATE students SET seat = 1 WHERE id = 2",
        "UPDATE students SET seat = 2 WHERE id = 1",
    )
    merge(first, second)
    assert rows(first, "students") == rows(second, "students") == [(1, "가", 2), (2, "나", 1), (3, "다", 3)]


def test_either_order_ends_the_same_and_merging_again_changes_nothing(pair, tmp_path):
    first, second = pair
    run(
        first,
        "INSERT INTO memos VALUES (101, 1, '왼쪽')",
        "UPDATE students SET name = '왼쪽' WHERE id = 2",
        "DELETE FROM students WHERE id = 3",
    )
    run(second, "INSERT INTO memos VALUES (102, 2, '오른쪽')", "UPDATE students SET name = '오른쪽' WHERE id = 2")
    set_time(first, "students", 2, 10)
    old = shutil.copyfile(first, tmp_path / "old.db")
    merge(first, second)
    merge(second, old)
    tables = ("students", "memos", "picked", "row_times")
    ended = [rows(first, table) for table in tables]
    assert ended == [rows(second, table) for table in tables]
    merge(first, second)
    merge(first, old)  # 이전 DB가 늦게 도착해도 그대로다
    assert ended == [rows(first, table) for table in tables]


def test_a_change_made_after_another_is_always_later(pair):
    """서버의 시계가 서로 달라도 나중에 고친 줄의 시각이 더 커야 한다."""
    first, _ = pair
    run(first, "UPDATE students SET name = '하나' WHERE id = 1")
    ahead = 4_000_000_000_000  # 2096년
    set_time(first, "students", 1, ahead)
    run(first, "UPDATE students SET name = '둘' WHERE id = 1")
    times = {key: at for name, key, at in rows(first, "row_times") if name == "students"}
    assert times["1"] == ahead + 1


def test_every_table_of_the_app_is_watched(tmp_path):
    file = tmp_path / "app.db"
    made = make_engine(f"sqlite:///{file.as_posix()}")
    Base.metadata.create_all(made)
    made.dispose()
    watch_rows(file)
    with closing(sqlite3.connect(file)) as db:
        keys = key_columns(db)
        watched = dict(
            db.execute("SELECT tbl_name, count(*) FROM sqlite_master WHERE type = 'trigger' GROUP BY tbl_name")
        )
    assert set(keys) == set(Base.metadata.tables)
    assert all(keys.values())
    assert watched == dict.fromkeys(keys, 3)


def test_numbers_never_repeat_and_fit_in_javascript():
    made = [new_number() for _ in range(2000)]
    assert made == sorted(set(made))
    assert made[-1] < 2**53
