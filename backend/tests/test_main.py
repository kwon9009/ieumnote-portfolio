"""진입점 시험 (P5-1): API 문서는 개발 환경에서만, 빌드한 화면은 API 뒤에 붙어 화면 주소를 바로 쳐도 열린다."""
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import APP_ENV
from app.main import app, mount_frontend


def test_api_docs_follow_the_environment():
    """/docs · /openapi.json은 dev에서만 — 시연 · 설치형에선 주소 구조를 내보내지 않는다 (P5 점검 2)."""
    assert (app.docs_url is not None) == (APP_ENV == "dev")
    assert (app.openapi_url is not None) == (APP_ENV == "dev")
    assert app.redoc_url is None


def test_built_screens_are_served_after_the_api(tmp_path):
    """dist의 파일은 그대로, 화면 주소는 index.html, /api/…는 끼지 않고, dist 밖은 절대 내보내지 않는다."""
    (tmp_path / "index.html").write_text("<html>이음노트</html>", encoding="utf-8")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path.parent / "outside.txt").write_text("secret", encoding="utf-8")
    test_app = FastAPI()

    @test_app.get("/api/health")
    def health():
        return {"status": "ok"}

    mount_frontend(test_app, tmp_path)
    client = TestClient(test_app)

    assert client.get("/api/health").json() == {"status": "ok"}  # API가 먼저
    assert client.get("/api/no-such").status_code == 404  # 없는 API 주소는 화면이 아니라 404
    assert "이음노트" in client.get("/").text
    assert "이음노트" in client.get("/students/12").text  # 화면 주소를 바로 쳐도 index.html
    assert client.get("/assets/app.js").text == "console.log(1)"  # 있는 파일은 그대로
    assert "immutable" in client.get("/assets/app.js").headers["cache-control"]  # 해시 이름 → 오래 캐시
    assert client.get("/").headers["cache-control"] == "no-cache"  # 화면 주소는 매번 재검증
    assert client.get("/assets/gone-OLD.js").status_code == 404  # 옛 빌드의 파일 이름 → index.html이 아니라 404 (빈 화면 방지)
    assert client.get("/%00").status_code == 404  # 이상한 글자 → 500이 아니라 404
    assert "secret" not in client.get("/../outside.txt").text  # dist 밖은 못 본다
    assert "secret" not in client.get("/assets/../../outside.txt").text


def test_without_a_dist_nothing_is_mounted():
    """FRONTEND_DIST를 비우면(개발 PC) 화면은 내보내지 않는다 — Vite가 맡는다."""
    test_app = FastAPI()
    mount_frontend(test_app, "")
    assert TestClient(test_app).get("/students").status_code == 404
