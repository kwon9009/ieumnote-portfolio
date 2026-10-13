def headers_for(client, email):
    """그 상담사로 로그인해서 Authorization 헤더를 만든다 (테스트 상담사 비밀번호는 모두 같다)."""
    response = client.post("/api/auth/login", data={"username": email, "password": "test-pass-1234"})
    assert response.status_code == 200, response.text   # 로그인이 실패하면 서버가 보낸 이유를 같이 보여 준다.
    return {"Authorization": f"Bearer {response.json()['access_token']}"}

def case_id_of(client, email, code):
    """그 상담사의 학생 목록에서, 학생 코드로 가장 최근 케이스 번호를 찾는다."""
    rows = client.get("/api/students", headers=headers_for(client, email)).json()
    return next(row["latest_case"]["id"] for row in rows if row["display_code"] == code)


def test_case_requires_login(client):
    """로그인하지 않고 케이스 상세를 요청하면 401 Unauthorized."""
    response = client.get("/api/cases/1")

    assert response.status_code == 401


def test_my_case_detail(client):
    """내 상담사 학생(중2-A-07)의 케이스 상세를 요청하면, 학생 코드와 상담일지 목록이 나온다."""
    case_id = case_id_of(client, "test@school.kr", "중2-A-07")

    response = client.get(f"/api/cases/{case_id}", headers=headers_for(client, "test@school.kr"))

    assert response.status_code == 200
    body = response.json()
    assert body["student"]["display_code"] == "중2-A-07"
    held = [note["held_at"] for note in body["notes"]]
    assert held == ["2026-08-12T14:00:00", "2026-06-30T14:00:00", "2026-05-12T14:00:00"]  # 최신순


def test_other_counselors_case_is_404(client):
    """다른 상담사 학생의 케이스를 요청하면 404 Not Found."""
    # 다른 상담사 학생(중1-A-02)의 케이스 번호를 알아낸 뒤, 내 토큰으로 그 번호를 직접 요청해 본다
    others_case_id = case_id_of(client, "other@school.kr", "중1-A-02")

    response = client.get(f"/api/cases/{others_case_id}", headers=headers_for(client, "test@school.kr"))

    assert response.status_code == 404  # 403이 아니라 404 — 그런 케이스가 있다는 것조차 알려 주지 않는다


def test_missing_and_others_case_look_the_same(client):
    """없는 케이스와 남의 케이스를 요청하면, 똑같이 404 Not Found가 나온다."""
    others_case_id = case_id_of(client, "other@school.kr", "중1-A-02")
    my_headers = headers_for(client, "test@school.kr")

    others = client.get(f"/api/cases/{others_case_id}", headers=my_headers)
    missing = client.get("/api/cases/9999", headers=my_headers)

    assert missing.status_code == 404
    assert others.json() == missing.json()  # 남의 케이스와 없는 케이스의 답이 글자까지 같다
