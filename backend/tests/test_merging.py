"""한 DB에서 갈라져 저마다 고쳐진 두 DB를 합치는 일 (core/merging.py). 서버를 오가며 합쳐지는 것은 test_visitors가 본다"""
import shutil
import sqlite3
from contextlib import closing

import pytest

from app.core.merging import key_columns, merge, new_number, watch_rows
from app.database import Base, make_engine


@pytest.fixture
def pair(tmp_path):
    """학생 셋과 메모가 든 DB를 둘로 가른 것"""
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
    assert rows(first, "picked") == [(7, 1), (7, 2)]   # 열쇠 칸이 둘인 표
    assert second.read_bytes() == before


@pytest.mark.parametrize("left, right, stays", [(10, 20, "오른쪽"), (20, 10, "왼쪽"), (20, 20, "왼쪽")])
def test_the_later_change_of_a_row_stays(pair, left, right, stays):
    """같은 줄을 양쪽에서 고쳤으면 나중에 고친 쪽이 남는다. 같은 때면 받는 쪽이 남는다"""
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
    merge(second, first)   # 지웠다는 것도 건너간다
    assert rows(second, "memos") == []


def test_a_row_whose_owner_is_gone_goes_too(pair):
    """한쪽에서 학생을 지웠는데 다른 쪽에서 그 학생의 메모를 더 나중에 고쳤다. 주인 없는 줄은 남기지 않는다"""
    first, second = pair
    run(first, "DELETE FROM students WHERE id = 1")   # 메모도 함께 지워진다
    run(second, "UPDATE memos SET content = '나중에 고침' WHERE id = 1")
    set_time(first, "memos", 1, 10)
    merge(first, second)
    assert [name for _, name, _ in rows(first, "students")] == ["나", "다"] and rows(first, "memos") == []


def test_a_seat_taken_on_both_sides_ends_with_one_row(pair):
    """등록 요청의 답이 끊겨 다른 서버에서 한 번 더 등록하면, 겹치면 안 되는 칸(자리)이 같은 줄이 둘 생긴다. 하나만 남고, 사라진 줄에 딸린 것도 함께 사라진다"""
    first, second = pair
    run(first, "INSERT INTO students VALUES (101, '라', 4)", "INSERT INTO memos VALUES (101, 101, '답이 끊긴 쪽의 메모')")
    run(second, "INSERT INTO students VALUES (102, '라', 4)")
    merge(first, second)
    assert rows(first, "students")[3:] == [(102, "라", 4)] and rows(first, "memos") == [(1, 1, "처음 메모")]
    merge(second, first)
    assert rows(second, "students") == rows(first, "students")


def test_seats_exchanged_on_one_side_come_over_whole(pair):
    """겹치면 안 되는 칸을 서로 바꾼 줄들도 그대로 건너간다"""
    first, second = pair
    run(second, "UPDATE students SET seat = 9 WHERE id = 1", "UPDATE students SET seat = 1 WHERE id = 2", "UPDATE students SET seat = 2 WHERE id = 1")
    merge(first, second)
    assert rows(first, "students") == rows(second, "students") == [(1, "가", 2), (2, "나", 1), (3, "다", 3)]


def test_either_order_ends_the_same_and_merging_again_changes_nothing(pair, tmp_path):
    first, second = pair
    run(first, "INSERT INTO memos VALUES (101, 1, '왼쪽')", "UPDATE students SET name = '왼쪽' WHERE id = 2", "DELETE FROM students WHERE id = 3")
    run(second, "INSERT INTO memos VALUES (102, 2, '오른쪽')", "UPDATE students SET name = '오른쪽' WHERE id = 2")
    set_time(first, "students", 2, 10)
    old = shutil.copyfile(first, tmp_path / "old.db")
    merge(first, second)
    merge(second, old)
    tables = ("students", "memos", "picked", "row_times")
    ended = [rows(first, table) for table in tables]
    assert ended == [rows(second, table) for table in tables]
    merge(first, second)
    merge(first, old)   # 옛 자료가 뒤늦게 와도 그대로다
    assert ended == [rows(first, table) for table in tables]


def test_a_change_made_after_another_is_always_later(pair):
    """시계가 뒤로 가도(서버끼리 시계가 어긋나도) 이어서 고친 줄의 때는 앞의 때보다 크다"""
    first, _ = pair
    run(first, "UPDATE students SET name = '하나' WHERE id = 1")
    ahead = 4_000_000_000_000   # 2096년
    set_time(first, "students", 1, ahead)
    run(first, "UPDATE students SET name = '둘' WHERE id = 1")
    assert dict((key, at) for name, key, at in rows(first, "row_times") if name == "students")["1"] == ahead + 1


def test_every_table_of_the_app_is_watched(tmp_path):
    file = tmp_path / "app.db"
    made = make_engine(f"sqlite:///{file.as_posix()}")
    Base.metadata.create_all(made)
    made.dispose()
    watch_rows(file)
    with closing(sqlite3.connect(file)) as db:
        keys = key_columns(db)
        watched = dict(db.execute("SELECT tbl_name, count(*) FROM sqlite_master WHERE type = 'trigger' GROUP BY tbl_name"))
    assert set(keys) == set(Base.metadata.tables) and all(keys.values())
    assert watched == dict.fromkeys(keys, 3)


def test_numbers_never_repeat_and_fit_in_javascript():
    made = [new_number() for _ in range(2000)]
    assert made == sorted(set(made)) and made[-1] < 2**53
