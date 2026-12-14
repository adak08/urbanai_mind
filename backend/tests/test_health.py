import socket

from fastapi.testclient import TestClient

from backend.src.main import create_app


def test_health_with_postgresql():
    with TestClient(create_app()) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_when_database_is_unreachable(monkeypatch):
    with socket.socket() as unused_endpoint:
        unused_endpoint.bind(("127.0.0.1", 0))
        _, port = unused_endpoint.getsockname()
        monkeypatch.setenv(
            "DATABASE_URL", f"postgresql+pg8000://unused@127.0.0.1:{port}/unused"
        )

        with TestClient(create_app()) as client:
            response = client.get("/health")

    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}
