def headers_for(client, email):
    """그 상담사로 로그인해서 Authorization 헤더를 만든다 (테스트 상담사 비밀번호는 모두 같다)"""
    token = client.post("/api/auth/login", data={"username": email, "password": "test-pass-1234"}).json()["access_token"]  # 로그인해서 토큰을 얻는다
    return {"Authorization": f"Bearer {token}"}  # 토큰을 Authorization 헤더에 넣어서 돌려준다

def codes_of(response):
    """응답에서 학생 코드만 순서대로 뽑는다."""
    return [row["display_code"] for row in response.json()]     # 학생 목록 응답에서 display_code만 뽑아서 리스트로 돌려준다

def test_students_requires_login(client):
    """학생 목록은 로그인해야 볼 수 있다."""
    response = client.get("/api/students")  # 로그인하지 않고 학생 목록을 요청하면

    assert response.status_code == 401

def test_only_my_students(client):
    """학생 목록은 로그인한 상담사의 학생만 나온다."""
    response = client.get("/api/students", headers=headers_for(client, "test@school.kr"))   # 로그인한 상담사(테스트@school.kr)가 자신의 학생들만 볼 수 있다

    assert response.status_code == 200
    assert "중1-A-02" not in codes_of(response)  # 다른 상담사(다른@school.kr)의 학생은 안 보인다
    assert len(codes_of(response)) == 5  # 테스트 상담사(테스트@school.kr)의 학생은 5명이다

def test_sorted_by_risk(client):
    """학생 목록은 위험도 순서대로 나온다."""
    response = client.get("/api/students", headers=headers_for(client, "test@school.kr"))

    # 위기 -> 주의 -> 관찰 -> 정상 -> 케이스 없음
    assert codes_of(response) == ["중2-A-07", "중3-B-12", "중1-B-09", "중3-C-21", "중2-C-11"]  # 위험도 순서대로 정렬되어야 한다

def test_latest_case_is_shown(client):
    """학생 목록에서 각 학생의 가장 최근 케이스가 붙어 나온다."""
    response = client.get("/api/students", headers=headers_for(client, "test@school.kr"))
    rows = {row["display_code"]: row for row in response.json()}    # 학생 코드별로 딕셔너리로 만들어서 돌려준다

    assert rows["중3-C-21"]["latest_case"]["risk_level"] == "none"  # 최근 케이스가 '정상'인 학생은 latest_case에 그 케이스가 붙어 나온다
    assert rows["중2-C-11"]["latest_case"] is None  # 케이스가 없던 학생은 latest_case가 None

def test_other_counselor_sees_only_theirs(client):
    """다른 상담사로 로그인하면, 그 상담사의 학생만 나온다."""
    response = client.get("/api/students", headers=headers_for(client, "other@school.kr"))

    assert codes_of(response) == ["중1-A-02"]  # 다른 상담사(다른@school.kr)의 학생은 1명뿐이다
