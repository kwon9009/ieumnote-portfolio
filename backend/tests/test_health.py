from fastapi.testclient import TestClient

from app.core.config import APP_ENV
from app.main import app

client = TestClient(app)

def test_health_check():    
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "ieumnote", "env": APP_ENV}  # env: 화면의 시연용 표시 기준 (P5-1)