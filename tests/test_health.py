"""Automated tests for root and health check endpoints."""

from collections.abc import Generator
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.database import get_db
from app.main import app


@pytest.fixture()
def isolated_client(tmp_path: Path) -> Generator[TestClient, None, None]:
    """Provide a TestClient backed by an isolated temporary SQLite database."""
    test_db_path = tmp_path / "test_health.db"
    test_engine = create_engine(
        f"sqlite:///{test_db_path.as_posix()}",
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=test_engine,
    )

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        test_engine.dispose()


def test_root_returns_200(isolated_client: TestClient) -> None:
    """Root endpoint should return HTTP 200 with application metadata."""
    response = isolated_client.get("/")

    assert response.status_code == 200
    data = response.json()
    assert data["application"] == settings.app_name
    assert data["status"] == "running"


def test_health_returns_200_and_db_connected(isolated_client: TestClient) -> None:
    """Health endpoint should return HTTP 200 and confirm database connectivity."""
    response = isolated_client.get("/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["application"] == settings.app_name
    assert data["database"] == "connected"


def test_health_returns_503_on_database_failure() -> None:
    """Health endpoint should return HTTP 503 when database execution fails."""

    class FailingSession:
        def execute(self, *_args: object, **_kwargs: object) -> None:
            raise SQLAlchemyError("Simulated database connection failure")

    def override_failing_db() -> Generator[FailingSession, None, None]:
        yield FailingSession()

    app.dependency_overrides[get_db] = override_failing_db  # type: ignore[assignment]
    try:
        with TestClient(app) as client:
            response = client.get("/health")

        assert response.status_code == 503
        data = response.json()
        assert data["status"] == "unhealthy"
        assert data["application"] == settings.app_name
        assert data["database"] == "disconnected"
    finally:
        app.dependency_overrides.clear()
