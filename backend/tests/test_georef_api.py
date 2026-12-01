"""API tests for georeferencing validation endpoints and demo auth flow."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_georef_validation_api_endpoints_and_demo_login(client: TestClient) -> None:
    cfg = client.get("/api/v1/auth/config")
    assert cfg.status_code == 200
    assert cfg.json()["demo_login_enabled"] is True

    demo = client.post("/api/v1/auth/demo-login")
    assert demo.status_code == 200
    headers = {"Authorization": f"Bearer {demo.json()['access_token']}"}

    syn = client.post(
        "/api/v1/georef/validate/synthetic",
        json={"sample_count": 60, "seed": 7, "altitude_agl_m": 80.0, "gimbal_pitch_deg": -55.0},
        headers=headers,
    )
    assert syn.status_code == 200
    body = syn.json()
    assert body["sample_count"] == 60
    assert body["meets_10m_target"] is True
    assert len(body["dominant_error_sources_json"]) >= 6

    gcp = client.post(
        "/api/v1/georef/validate/gcp",
        json={
            "observations": [
                {
                    "label": "GCP-1",
                    "pixel_x": 640.0,
                    "pixel_y": 360.0,
                    "true_lat": 13.0068,
                    "true_lon": 80.2570,
                    "drone_lat": 13.0068,
                    "drone_lon": 80.2570,
                    "drone_alt_agl_m": 100.0,
                    "yaw_deg": 0.0,
                    "pitch_deg": -90.0,
                }
            ]
        },
        headers=headers,
    )
    assert gcp.status_code == 200
    assert gcp.json()["mean_error_m"] < 1e-3

    history = client.get("/api/v1/georef/validations", headers=headers)
    assert history.status_code == 200
    assert len(history.json()) >= 2
