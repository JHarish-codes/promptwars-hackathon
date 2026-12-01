"""Tests for authentication, role-based access control, and security controls."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.security import AuthenticatedUser, create_stream_token
from tests.conftest import make_synthetic_mp4


def test_unauthenticated_requests_rejected(client: TestClient) -> None:
    assert client.get("/api/v1/missions").status_code == 401
    assert client.get("/api/v1/georef/validations").status_code == 401
    assert client.get("/api/v1/uploads/nonexistent/media").status_code == 401


def test_login_roles_and_rbac_enforcement(
    client: TestClient,
    operator_headers: dict[str, str],
    viewer_headers: dict[str, str],
) -> None:
    bad = client.post("/api/v1/auth/login", json={"username": "operator", "password": "wrong"})
    assert bad.status_code == 401

    me_op = client.get("/api/v1/auth/me", headers=operator_headers)
    assert me_op.status_code == 200
    assert me_op.json()["role"] == "operator"

    me_vw = client.get("/api/v1/auth/me", headers=viewer_headers)
    assert me_vw.status_code == 200
    assert me_vw.json()["role"] == "viewer"

    # Viewer cannot mutate state or trigger compute jobs
    forbidden_create = client.post(
        "/api/v1/missions",
        json={"name": "Viewer Attempt", "disaster_type": "flood", "location_name": "Test"},
        headers=viewer_headers,
    )
    assert forbidden_create.status_code == 403

    forbidden_val = client.post(
        "/api/v1/georef/validate/synthetic",
        json={"sample_count": 30},
        headers=viewer_headers,
    )
    assert forbidden_val.status_code == 403

    # Viewer can read missions created by operator
    created = client.post(
        "/api/v1/missions",
        json={"name": "Adyar Flood", "disaster_type": "flood", "location_name": "Chennai"},
        headers=operator_headers,
    )
    assert created.status_code == 201
    assert client.get("/api/v1/missions", headers=viewer_headers).status_code == 200


def test_security_headers_and_tampered_token_rejected(client: TestClient) -> None:
    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.headers.get("X-Content-Type-Options") == "nosniff"
    assert health.headers.get("X-Frame-Options") == "DENY"

    tampered = client.get("/api/v1/missions", headers={"Authorization": "Bearer abc.def.ghi"})
    assert tampered.status_code == 401


def test_stream_token_scoped_to_file_and_kind(
    client: TestClient,
    operator_headers: dict[str, str],
    test_settings: Settings,
    tmp_path: Path,
) -> None:
    m = client.post(
        "/api/v1/missions",
        json={"name": "Stream Scope Test", "disaster_type": "flood", "location_name": "Chennai"},
        headers=operator_headers,
    ).json()

    vid = make_synthetic_mp4(tmp_path / "clip.mp4")
    with vid.open("rb") as fp:
        up = client.post(
            f"/api/v1/missions/{m['id']}/uploads/video",
            files={"file": ("../../traversal_attempt.mp4", fp, "video/mp4")},
            headers=operator_headers,
        )
    assert up.status_code == 201
    file_id = up.json()["id"]
    assert ".." not in up.json()["original_filename"]

    # Wrong file_id or wrong kind in stream token must fail
    wrong_file_tok = create_stream_token(
        AuthenticatedUser("operator", "operator"),
        file_id="other-file-id",
        kind="original",
        settings=test_settings,
    )
    assert client.get(f"/api/v1/uploads/{file_id}/media?kind=original&stream_token={wrong_file_tok}").status_code == 401

    tok_resp = client.get(
        f"/api/v1/uploads/{file_id}/stream-token?kind=original",
        headers=operator_headers,
    )
    assert tok_resp.status_code == 200
    stream_url = tok_resp.json()["stream_url"]
    assert client.get(stream_url).status_code == 200
