from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from app.main import app, settings


def test_liveness_and_cors():
    origin = settings.origin
    with TestClient(app) as client:
        response = client.get("/health/live", headers={"Origin": origin})
        assert response.json() == {"status": "ok"}
        assert response.headers["access-control-allow-origin"] == origin
        denied = client.get(
            "/health/live", headers={"Origin": "https://invalid.example"}
        )
        assert "access-control-allow-origin" not in denied.headers


def test_readiness(monkeypatch):
    with TestClient(app) as client:
        deps = app.state.dependencies
        monkeypatch.setattr(deps, "database", AsyncMock(return_value=1))
        ping = AsyncMock(return_value=True)
        monkeypatch.setattr(deps.redis, "ping", ping)
        assert client.get("/health/ready").status_code == 200
        ping.side_effect = TimeoutError()
        result = client.get("/health/ready")
        assert result.status_code == 503
        assert result.json()["checks"] == {"postgres": True, "redis": False}


def test_private_errors(monkeypatch, capfd):
    with TestClient(app) as client:
        monkeypatch.setattr(
            app.state.dependencies,
            "checks",
            AsyncMock(side_effect=ValueError("private-marker")),
        )
        response = client.get("/health/ready?token=private-marker")
        assert response.status_code == 500
        assert "private-marker" not in response.text + capfd.readouterr().err
