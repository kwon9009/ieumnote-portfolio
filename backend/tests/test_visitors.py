"""방문자별 DB(core/visitors.py).

서버 여러 대를 한 프로세스에 두고, 브라우저(frontend/src/visitor.ts)가 하는 일은 Browser가 대신한다.
"""

import json
import random
import shutil
import threading
from datetime import timedelta
from types import SimpleNamespace

import pytest
from conftest import add_test_data
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core import trial, visitors
from app.core.clock import now_kst
from app.core.visitors import (
    ASK,
    AWAY,
    ENVELOPE,
    HEADER,
    NEW,
    RESEND,
    RESTART,
    VisitorMiddleware,
    Visitors,
    read_database,
    unwrap,
    visitor_db,
    wrap,
)
from app.database import Base, get_db, make_engine
from app.main import app
from app.models import Counselor
from app.routers import auth
from app.services.builtin_assessments import sync_builtin_assessments

SHAPE = "0123456789ab"


class Browser:
    """방문자 한 명의 브라우저. 번호와 DB를 들고 있다가 서버가 달라고 하면 붙여서 다시 보낸다."""

    def __init__(self):
        self.mark, self.kept, self.token, self.asked = NEW, None, None, 0

    def send(self, server, method, path, **what):
        request = server.client.build_request(method, path, **what)
        body = request.read()
        headers = {"content-type": request.headers["content-type"]} if "content-type" in request.headers else {}
        if self.token:
            headers["authorization"] = f"Bearer {self.token}"
        answer = self._open(server.client.request(method, path, content=body, headers={**headers, HEADER: self.mark}))
        if answer == ASK:
            self.asked += 1
            head = {"method": method, "path": path, "headers": [*headers.items(), (HEADER, self.mark)]}
            answer = self._open(
                server.client.post(RESEND, content=wrap(head, body, self.kept), headers={"content-type": ENVELOPE})
            )
        if answer == RESTART:
            self.mark, self.kept = NEW, None
            answer = self._open(server.client.request(method, path, content=body, headers={**headers, HEADER: NEW}))
        return answer

    def _open(self, response):
        if response.headers.get("content-type") != ENVELOPE:
            self.mark = response.headers.get(HEADER, self.mark)
            return SimpleNamespace(
                status=response.status_code, body=response.content, json=response.json, headers=response.headers
            )
        head, body, data = unwrap(response.content)
        if head["kind"] != "answer":
            return head["kind"]
        self.mark, self.kept = head["mark"], data
        return SimpleNamespace(
            status=head["status"], body=body, json=lambda: json.loads(body), headers=dict(head["headers"])
        )

    def enter(self, server):
        self.token = self.send(server, "POST", "/api/auth/trial").json()["access_token"]
        return self

    def memo(self, server, content):
        answer = self.send(server, "POST", "/api/memos", json={"content": content})
        assert answer.status == 201
        return answer.json()["id"]

    def memos(self, server):
        return {one["content"] for one in self.send(server, "GET", "/api/dashboard").json()["memos"]}

    def code(self, server):
        """검사를 시작하고 다른 기기에서 열 코드를 만든다. (실시 번호, 코드)"""
        student = self.send(server, "GET", "/api/students").json()[0]["id"]
        run = self.send(
            server, "POST", "/api/runs", json={"student_id": student, "assessment_id": "gad_7", "mode": "onscreen"}
        ).json()["id"]
        return run, self.send(server, "POST", f"/api/runs/{run}/code").json()["code"]


@pytest.fixture
def base(tmp_path):
    """가상 데이터가 든 DB."""
    file = tmp_path / "base.db"
    made = make_engine(f"sqlite:///{file.as_posix()}")
    Base.metadata.create_all(made)
    with Session(bind=made) as db:
        add_test_data(db)
        sync_builtin_assessments(db)
        db.commit()
    made.dispose()
    return file


@pytest.fixture
def new_server(base, tmp_path, monkeypatch):
    """서버를 한 대씩 만드는 함수. 실제 체험판처럼 TrialMiddleware를 안쪽에 둔다."""
    monkeypatch.setattr(auth, "TRIAL", True)
    app.dependency_overrides[get_db] = visitor_db
    made = []

    def start(shape=SHAPE, refill=lambda: None):
        folder = tmp_path / f"server{len(made)}"
        folder.mkdir()
        own = shutil.copyfile(base, folder / "trial.db")
        store = Visitors(own, folder / "visitors", shape, refill)
        made.append(
            SimpleNamespace(
                store=store, base=own, client=TestClient(VisitorMiddleware(trial.TrialMiddleware(app), store))
            )
        )
        return made[-1]

    yield start
    app.dependency_overrides.pop(get_db)
    for server in made:
        for visitor in list(server.store.here.values()):
            visitor.close()


def test_what_a_visitor_wrote_follows_to_another_server(new_server):
    one, two = new_server(), new_server()
    visitor = Browser().enter(one)
    visitor.memo(one, "첫째")
    assert visitor.asked == 0
    assert "첫째" in visitor.memos(two)
    assert visitor.asked == 1
    visitor.memos(two)
    assert visitor.asked == 1  # 한 번 받은 뒤에는 다시 묻지 않는다
    visitor.memo(two, "둘째")
    mark = visitor.mark
    # 첫째 서버의 DB가 이전 판이라 다시 물었다
    assert {"첫째", "둘째"} <= visitor.memos(one)
    assert visitor.asked == 2
    assert visitor.mark == mark


def test_any_route_gives_the_same_result_as_one_server(new_server):
    def walk(pick):
        visitor, seen = Browser(), []
        visitor.enter(pick())
        student = visitor.send(pick(), "GET", "/api/students").json()[0]["id"]
        for no in range(6):
            memo = visitor.memo(pick(), f"메모 {no}")
            if no % 2:
                seen.append(visitor.send(pick(), "DELETE", f"/api/memos/{memo}").status)
            run = visitor.send(
                pick(), "POST", "/api/runs", json={"student_id": student, "assessment_id": "gad_7", "mode": "paper"}
            ).json()["id"]
            for item in range(1, 8):
                seen.append(
                    visitor.send(
                        pick(), "PUT", f"/api/runs/{run}/answers/{item}", json={"value": (item + no) % 4}
                    ).status
                )
            seen.append(visitor.send(pick(), "POST", f"/api/runs/{run}/submit").status)
            seen.append(visitor.send(pick(), "GET", f"/api/runs/{run}").json()["total_score"])
        return seen, sorted(visitor.memos(pick())), visitor.asked

    alone, dice = new_server(), random.Random(7)
    several = [new_server() for _ in range(3)]
    seen, memos, asked = walk(lambda: alone)
    mixed_seen, mixed_memos, mixed_asked = walk(lambda: dice.choice(several))
    assert (mixed_seen, mixed_memos) == (seen, memos)
    assert "메모 4" in memos
    assert "메모 5" not in memos
    assert asked == 0
    assert mixed_asked > 20


def test_what_was_written_stays_even_if_the_answer_was_lost(new_server):
    """응답이 끊기면 그 서버의 DB만 앞서간다. 다른 서버에서 이어 쓴 것과 합쳐져야 한다."""
    one, two = new_server(), new_server()
    visitor = Browser().enter(one)
    visitor.memo(one, "처음")
    mark, kept = visitor.mark, visitor.kept
    visitor.memo(one, "답이 끊긴 메모")
    visitor.mark, visitor.kept = mark, kept  # 응답을 받지 못한 브라우저는 이전 판을 들고 있다
    visitor.memo(two, "이어서 쓴 메모")
    assert "답이 끊긴 메모" not in visitor.memos(two)
    assert {"처음", "답이 끊긴 메모", "이어서 쓴 메모"} <= visitor.memos(one)
    assert {"처음", "답이 끊긴 메모", "이어서 쓴 메모"} <= visitor.memos(two)


def test_visitors_do_not_see_each_other(new_server):
    server = new_server()
    before = read_database(server.base)
    first, second = Browser().enter(server), Browser().enter(server)
    first.memo(server, "나만 보는 메모")
    assert "나만 보는 메모" in first.memos(server)
    assert "나만 보는 메모" not in second.memos(server)
    assert "나만 보는 메모" not in Browser().enter(server).memos(server)
    assert read_database(server.base) == before


def test_data_the_server_did_not_lock_is_not_used(new_server):
    """브라우저에서 고쳤거나, 다른 키나 이전 구조로 만든 DB는 열지 않고 처음부터 시작한다."""
    one, two, newer = new_server(), new_server(), new_server(shape="ba9876543210")
    visitor = Browser().enter(one)
    visitor.memo(one, "적은 것")
    mark, kept = visitor.mark, visitor.kept
    number = mark.split(".")[0]
    assert b"SQLite format 3" not in kept
    for changed in (kept[:-1] + bytes([kept[-1] ^ 1]), b"", b"SQLite format 3\0" * 100):
        visitor.mark, visitor.kept = mark, changed
        assert "적은 것" not in visitor.memos(two)
        assert visitor.mark.split(".")[0] != number
    visitor.mark, visitor.kept = mark, kept
    assert "적은 것" not in visitor.memos(newer)
    visitor.mark, visitor.kept = mark, kept
    assert "적은 것" in visitor.memos(two)
    for nonsense in ("", "abc", "../../x.1", f"{number}.x", f"{number}.0123456789"):
        visitor.mark = nonsense
        assert visitor.send(two, "GET", "/api/students").status == 200


def test_an_old_visit_starts_over_only_at_the_door(new_server, monkeypatch):
    """하루가 지나면 가상 데이터의 날짜가 맞지 않아 새로 시작한다. 쓰는 중에는 끊지 않는다."""
    server = new_server()
    visitor = Browser().enter(server)
    visitor.memo(server, "어제 적은 것")
    assert "어제 적은 것" in visitor.enter(server).memos(server)
    later = visitors.time.time() + visitors.KEEP_SECONDS + 60
    monkeypatch.setattr(visitors, "time", SimpleNamespace(time=lambda: later))
    assert "어제 적은 것" in visitor.memos(server)
    assert "어제 적은 것" not in visitor.enter(server).memos(server)


def test_a_server_left_on_overnight_refills_the_sample(new_server, monkeypatch):
    filled = []
    server = new_server(refill=lambda: filled.append(1))
    Browser().enter(server)
    assert filled == []
    tomorrow = now_kst() + timedelta(days=1)
    monkeypatch.setattr(visitors, "now_kst", lambda: tomorrow)
    Browser().enter(server)
    Browser().enter(server)
    assert filled == [1]


def test_a_phone_with_the_code_joins_the_counselor(new_server):
    server, elsewhere = new_server(), new_server()
    counselor, phone = Browser().enter(server), Browser()
    Browser().enter(server)
    run, code = counselor.code(server)
    phone.token = phone.send(server, "POST", "/api/go", json={"code": f"{code[:3]} {code[3:]}"}).json()["access_token"]
    assert phone.mark.split(".")[0] == counselor.mark.split(".")[0]
    for item in range(1, 8):
        assert phone.send(server, "PUT", f"/api/take/answers/{item}", json={"value": 1}).status == 204
    assert counselor.send(server, "GET", f"/api/runs/{run}/code").json()["seen_count"] == 7
    assert phone.send(elsewhere, "POST", "/api/take/submit").status == 204
    assert phone.send(elsewhere, "GET", "/api/take/status").status == 200
    same = Browser()  # 같은 브라우저의 다른 탭
    _, code = counselor.code(server)
    same.mark, same.kept = counselor.mark, counselor.kept
    assert same.send(elsewhere, "POST", "/api/go", json={"code": code}).status == 200


def test_a_phone_tries_again_until_a_server_knows_the_code(new_server):
    """코드를 만든 방문자를 모르는 서버는 코드가 틀렸는지도 알 수 없어 AWAY로 답한다."""
    server, elsewhere = new_server(), new_server()
    counselor, phone, guest = Browser().enter(server), Browser(), Browser().enter(elsewhere)
    run, code = counselor.code(server)
    assert phone.send(elsewhere, "POST", "/api/go", json={"code": code}) == AWAY
    assert guest.send(elsewhere, "POST", "/api/go", json={"code": code}) == AWAY
    assert len(elsewhere.store.here) == 1
    counselor.send(elsewhere, "GET", f"/api/runs/{run}/code")
    assert phone.send(elsewhere, "POST", "/api/go", json={"code": code}).status == 200


def test_old_data_does_not_cover_what_the_phone_added(new_server):
    """늦게 도착한 이전 DB가 휴대폰에서 넣은 답을 덮어쓰지 않아야 한다."""
    one, two = new_server(), new_server()
    counselor, phone = Browser().enter(one), Browser()
    run, code = counselor.code(one)
    phone.token = phone.send(one, "POST", "/api/go", json={"code": code}).json()["access_token"]
    for server, item in ((two, 1), (one, 2)):
        assert phone.send(server, "PUT", f"/api/take/answers/{item}", json={"value": 1}).status == 204
    assert one.store.revive(counselor.kept).mark == phone.mark
    assert counselor.send(one, "GET", f"/api/runs/{run}/code").json()["seen_count"] == 2
    assert counselor.asked == 0
    assert counselor.mark == phone.mark


def test_the_counselor_sees_the_phone_on_any_route(new_server):
    dice, servers = random.Random(5), [new_server() for _ in range(3)]

    def look(counselor, run):
        return counselor.send(dice.choice(servers), "GET", f"/api/runs/{run}/code").json()

    for _ in range(6):
        counselor, phone = Browser().enter(dice.choice(servers)), Browser()
        run, code = counselor.code(dice.choice(servers))
        opened = AWAY
        for _ in range(30):
            look(counselor, run)
            opened = phone.send(dice.choice(servers), "POST", "/api/go", json={"code": code})
            if opened != AWAY:
                break
        phone.token = opened.json()["access_token"]
        for item in range(1, 8):
            assert phone.send(dice.choice(servers), "PUT", f"/api/take/answers/{item}", json={"value": 1}).status == 204
            look(counselor, run)
        assert phone.send(dice.choice(servers), "POST", "/api/take/submit").status == 204
        told = False
        for _ in range(30):
            phone.send(dice.choice(servers), "GET", "/api/take/status")
            told = told or look(counselor, run)["finished_at"] is not None
        assert told
        assert look(counselor, run)["seen_count"] == 7


def test_the_history_carried_along_stays_short(new_server, monkeypatch):
    monkeypatch.setattr(visitors, "MAX_EDITIONS", 3)
    server = new_server()
    visitor = Browser().enter(server)
    for no in range(5):
        visitor.memo(server, f"메모 {no}")
    held = server.store.here[visitor.mark.split(".")[0]]
    assert len(held.editions) == 3
    assert held.mark == visitor.mark


def test_phones_answering_together_all_stay(new_server):
    """학급 검사 중인 휴대폰 두 대가 서로 다른 서버에만 연결된 경우."""
    one, two = new_server(), new_server()
    desk, phones = Browser().enter(one), {7: Browser(), 8: Browser()}
    assert (
        desk.send(
            one, "POST", "/api/students", json={"name": "시험학생", "grade": 2, "class_no": 1, "number": 8}
        ).status
        == 201
    )
    session = desk.send(
        one, "POST", "/api/class-sessions", json={"assessment_id": "gad_7", "grade": 2, "class_no": 1}
    ).json()
    address = f"/api/class-sessions/{session['id']}"
    desk.send(two, "GET", address)  # 두 서버 모두 코드를 알게 한다
    route = {7: one, 8: two}
    for number, phone in phones.items():
        joined = phone.send(route[number], "POST", f"/api/class/{session['code']}/join", json={"number": number})
        phone.token = joined.json()["access_token"]
    for item in range(1, 8):
        for number, phone in phones.items():
            assert (
                phone.send(route[number], "PUT", f"/api/take/answers/{item}", json={"value": number - 6}).status == 204
            )
    for number, phone in phones.items():
        assert phone.send(route[number], "POST", "/api/take/submit").status == 204
    for server in (two, one, two):  # 두 서버의 DB가 상담사의 브라우저를 거쳐 합쳐진다
        seen = {
            row["number"]: (row["status"], row["total_score"])
            for row in desk.send(server, "GET", address).json()["rows"]
        }
    assert (seen[7], seen[8]) == (("done", 7), ("done", 14))
    asked = [phone.asked for phone in phones.values()]
    for phone in phones.values():
        assert phone.send(one, "GET", "/api/take/status").json() == {"finished": True}
    assert [phone.asked for phone in phones.values()] == asked


def test_a_class_code_is_found_too(new_server):
    server = new_server()
    counselor, phone = Browser().enter(server), Browser()
    seat = counselor.send(server, "GET", "/api/students").json()[0]["display_code"]
    grade, class_no, number = (int(part) for part in seat.split("-"))
    code = counselor.send(
        server, "POST", "/api/class-sessions", json={"assessment_id": "gad_7", "grade": grade, "class_no": class_no}
    ).json()["code"]
    assert phone.send(server, "POST", f"/api/class/{code}/join", json={"number": number}).status == 200
    assert phone.mark.split(".")[0] == counselor.mark.split(".")[0]


def test_closed_requests_stay_closed_inside_the_envelope(new_server):
    server = new_server()
    visitor = Browser().enter(server)
    head = {
        "method": "PUT",
        "path": "/api/counselors/me/password",
        "headers": [
            ("authorization", f"Bearer {visitor.token}"),
            ("content-type", "application/json"),
            (HEADER, visitor.mark),
        ],
    }
    answer = server.client.post(RESEND, content=wrap(head, b'{"current": "a", "password": "b"}', visitor.kept))
    assert (answer.status_code, answer.json()) == (403, {"detail": trial.MESSAGE})


@pytest.mark.parametrize(
    "raw",
    [
        b"",
        b"\0\0",
        b"\0\0\0\x02{}",
        b"\xff\xff\xff\xff{}",
        b"\0\0\0\x04null",
        wrap({"method": "GET", "path": "/", "headers": []}),
        wrap({"method": "GET", "path": RESEND, "headers": []}),
        wrap({"method": "GET", "path": "/api/students", "headers": [["a"]]}),
        wrap({"method": 1, "path": "/api/students", "headers": []}),
    ],
)
def test_a_broken_envelope_is_refused(new_server, raw):
    assert new_server().client.post(RESEND, content=raw).status_code == 400


def test_a_client_that_does_not_know_the_envelope_gets_plain_answers(new_server):
    """헤더를 보내지 않는 클라이언트에는 일반 응답을 준다."""
    server = new_server()
    assert server.client.get("/api/health").json()["status"] == "ok"
    refused = server.client.get("/api/students")
    assert (refused.status_code, refused.headers["content-type"]) == (401, "application/json")
    assert server.store.here == {}


def test_only_the_recent_visitors_stay_and_the_rest_come_back(new_server, monkeypatch):
    monkeypatch.setattr(visitors, "MAX_VISITORS", 2)
    server = new_server()
    first = Browser().enter(server)
    first.memo(server, "먼저 온 사람")
    for _ in range(3):
        Browser().enter(server)
    assert len(server.store.here) == 2
    assert len(list(server.store.folder.iterdir())) == 2
    assert first.asked == 0
    assert "먼저 온 사람" in first.memos(server)
    assert first.asked == 1


def test_a_file_in_use_is_removed_only_after_the_request(new_server):
    server = new_server()
    visitor = Browser().enter(server)
    holding = server.store.take("/api/students", b"", visitor.mark, None)
    server.store.here.pop(holding.number).close()
    assert holding.file.exists()
    server.store.leave(holding)
    assert not holding.file.exists()


def test_data_too_large_to_carry(new_server, monkeypatch):
    """한도를 넘은 DB는 내려보내지 않는다. 다른 서버로 가면 마지막으로 받은 DB로 돌아간다."""
    one, two = new_server(), new_server()
    visitor = Browser().enter(one)
    visitor.memo(one, "작을 때")
    monkeypatch.setattr(visitors, "MAX_KEEP", 10)
    visitor.memo(one, "커진 뒤")
    assert {"작을 때", "커진 뒤"} <= visitor.memos(one)
    monkeypatch.setattr(visitors, "MAX_KEEP", 2_500_000)
    assert visitor.memos(two) >= {"작을 때"}
    assert "커진 뒤" not in visitor.memos(two)


def test_requests_at_the_same_time(new_server):
    server = new_server()
    visitors_now = [Browser().enter(server) for _ in range(3)]
    marks, wrong = [one.mark for one in visitors_now], []

    def write(who, no):
        copy = Browser()
        copy.mark, copy.token = marks[who], visitors_now[who].token
        if copy.send(server, "POST", "/api/memos", json={"content": f"{who}번의 {no}"}).status != 201:
            wrong.append((who, no))

    threads = [threading.Thread(target=write, args=(who, no)) for who in range(3) for no in range(5)]
    for one in threads:
        one.start()
    for one in threads:
        one.join()
    assert wrong == []
    for who, visitor in enumerate(visitors_now):
        assert {memo for memo in visitor.memos(server) if "번의" in memo} == {f"{who}번의 {no}" for no in range(5)}
        assert len(server.store.here[visitor.mark.split(".")[0]].editions) == 6  # 처음의 판과 다섯 번의 변경


def test_reading_does_not_send_the_data_again(new_server):
    server = new_server()
    visitor = Browser().enter(server)
    mark = visitor.mark
    raw = server.client.get("/api/students", headers={HEADER: mark, "authorization": f"Bearer {visitor.token}"})
    assert raw.headers["content-type"] == "application/json"
    assert visitor.memos(server) == visitor.memos(server)
    assert visitor.mark == mark
    # 방문자 번호만으로는 로그인되지 않는다
    assert server.client.get("/api/students", headers={HEADER: mark}).status_code == 401


def test_the_counselor_is_the_same_person_in_every_copy(new_server):
    one, two = new_server(), new_server()
    visitor = Browser().enter(one)
    me = visitor.send(two, "GET", "/api/auth/me").json()["email"]
    with Session(bind=make_engine(f"sqlite:///{one.base.as_posix()}")) as db:
        assert me == db.query(Counselor).order_by(Counselor.id).first().email
