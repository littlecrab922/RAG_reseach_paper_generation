from fastapi.testclient import TestClient

from ai_service.main import app

client = TestClient(app)


def test_health_check() -> None:
    response = client.get("/internal/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "success": True,
        "data": {
            "status": "ok",
            "service": "RAG AI Service",
            "version": "0.1.0",
            "environment": "local",
        },
    }


def test_openapi_contains_health_endpoint() -> None:
    response = client.get("/openapi.json")

    assert response.status_code == 200
    assert "/internal/v1/health" in response.json()["paths"]

