from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import APP_ENV
from app.main import app, mount_frontend


def test_api_docs_follow_the_environment():
    assert (app.docs_url is not None) == (APP_ENV == "dev")
    assert (app.openapi_url is not None) == (APP_ENV == "dev")
    assert app.redoc_url is None


def test_built_screens_are_served_after_the_api(tmp_path):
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

    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/no-such").status_code == 404
    assert "이음노트" in client.get("/").text
    assert "이음노트" in client.get("/students/12").text
    assert client.get("/assets/app.js").text == "console.log(1)"
    assert "immutable" in client.get("/assets/app.js").headers["cache-control"]
    assert client.get("/").headers["cache-control"] == "no-cache"
    assert client.get("/assets/gone-OLD.js").status_code == 404
    assert client.get("/%00").status_code == 404
    assert "secret" not in client.get("/../outside.txt").text
    assert "secret" not in client.get("/assets/../../outside.txt").text


def test_without_a_dist_nothing_is_mounted():
    test_app = FastAPI()
    mount_frontend(test_app, "")
    assert TestClient(test_app).get("/students").status_code == 404
