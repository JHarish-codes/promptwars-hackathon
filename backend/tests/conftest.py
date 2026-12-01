"""Pytest fixtures and isolated temporary environment configuration."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.db.database import Base, build_engine, get_db, init_db
from app.main import create_app


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    storage_dir = tmp_path / "storage"
    models_dir = tmp_path / "models"
    db_path = tmp_path / "test_meetpu.db"
    settings = Settings(
        app_env="development",
        database_url=f"sqlite:///{db_path.as_posix()}",
        storage_dir=storage_dir,
        models_dir=models_dir,
        sample_data_dir=Path(__file__).resolve().parents[2] / "sample_data",
        auth_secret_key="test-secret-key-for-meetpu-ai-pytest-suite-only",
        auth_demo_login_enabled=True,
        auth_operator_username="operator",
        auth_operator_password="op-test-password",
        auth_viewer_username="viewer",
        auth_viewer_password="vw-test-password",
        max_upload_mb=10,
        rate_limit_requests_per_min=1000,
    )
    settings.ensure_directories()
    return settings


@pytest.fixture()
def client(test_settings: Settings) -> Generator[TestClient, None, None]:
    engine = build_engine(test_settings.database_url)
    init_db(target_engine=engine)
    from sqlalchemy.orm import sessionmaker

    testing_session_local = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    def _override_settings() -> Settings:
        return test_settings

    def _override_db():
        db = testing_session_local()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_settings] = _override_settings
    app.dependency_overrides[get_db] = _override_db

    with TestClient(app) as tc:
        yield tc

    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture()
def operator_headers(client: TestClient) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": "operator", "password": "op-test-password"},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def viewer_headers(client: TestClient) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": "viewer", "password": "vw-test-password"},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def make_synthetic_mp4(path: Path, frames: int = 12, fps: float = 6.0, width: int = 320, height: int = 240) -> Path:
    """Create a small valid MP4 video with moving rectangle shapes for test pipelines."""
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
    assert writer.isOpened()
    try:
        for i in range(frames):
            img = np.full((height, width, 3), (40, 55, 65), dtype=np.uint8)
            x = 30 + i * 12
            cv2.rectangle(img, (x, 90), (x + 40, 170), (220, 180, 70), -1)
            writer.write(img)
    finally:
        writer.release()
    return path
