"""Tests for mission management and strict file upload validation."""

from __future__ import annotations

import io
import json
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from tests.conftest import make_synthetic_mp4


def test_mission_crud_and_upload_validation(
    client: TestClient,
    operator_headers: dict[str, str],
    tmp_path: Path,
) -> None:
    created = client.post(
        "/api/v1/missions",
        json={
            "name": "Velachery Flood Assessment",
            "disaster_type": "flood",
            "location_name": "Velachery, Chennai",
            "center_lat": 12.9815,
            "center_lon": 80.2180,
        },
        headers=operator_headers,
    )
    assert created.status_code == 201
    mission_id = created.json()["id"]

    # Reject disallowed extension
    bad_ext = client.post(
        f"/api/v1/missions/{mission_id}/uploads/video",
        files={"file": ("malware.exe", b"MZ\x90\x00", "application/octet-stream")},
        headers=operator_headers,
    )
    assert bad_ext.status_code == 422

    # Reject empty file
    empty_vid = client.post(
        f"/api/v1/missions/{mission_id}/uploads/video",
        files={"file": ("empty.mp4", b"", "video/mp4")},
        headers=operator_headers,
    )
    assert empty_vid.status_code == 422

    # Reject corrupted video bytes
    corrupt_vid = client.post(
        f"/api/v1/missions/{mission_id}/uploads/video",
        files={"file": ("fake.mp4", b"not-a-real-mp4-container", "video/mp4")},
        headers=operator_headers,
    )
    assert corrupt_vid.status_code == 422

    # Reject corrupted image bytes
    corrupt_img = client.post(
        f"/api/v1/missions/{mission_id}/uploads/image",
        files={"file": ("fake.jpg", b"not-an-image", "image/jpeg")},
        headers=operator_headers,
    )
    assert corrupt_img.status_code == 422

    # Reject invalid camera calibration
    bad_calib = client.post(
        f"/api/v1/missions/{mission_id}/uploads/camera_calibration",
        files={"file": ("calib.json", json.dumps({"fx": -10, "fy": 100}).encode("utf-8"), "application/json")},
        headers=operator_headers,
    )
    assert bad_calib.status_code == 422

    # Reject oversized file (>10 MB test limit)
    oversized = client.post(
        f"/api/v1/missions/{mission_id}/uploads/video",
        files={"file": ("huge.mp4", b"\x00" * (11 * 1024 * 1024), "video/mp4")},
        headers=operator_headers,
    )
    assert oversized.status_code == 413

    # Valid video upload extracts exact frame metadata
    vid_path = make_synthetic_mp4(tmp_path / "valid.mp4", frames=10, fps=5.0, width=320, height=240)
    with vid_path.open("rb") as fp:
        good_vid = client.post(
            f"/api/v1/missions/{mission_id}/uploads/video",
            files={"file": ("uav_recon.mp4", fp, "video/mp4")},
            headers=operator_headers,
        )
    assert good_vid.status_code == 201
    meta = good_vid.json()["metadata_json"]
    assert meta["width"] == 320
    assert meta["height"] == 240
    assert meta["frame_count"] == 10

    # Valid image upload
    img_buf = io.BytesIO()
    Image.new("RGB", (640, 480), color=(30, 80, 120)).save(img_buf, format="PNG")
    img_buf.seek(0)
    good_img = client.post(
        f"/api/v1/missions/{mission_id}/uploads/image",
        files={"file": ("frame.png", img_buf, "image/png")},
        headers=operator_headers,
    )
    assert good_img.status_code == 201
    assert good_img.json()["metadata_json"]["width"] == 640

    # Delete mission cleans up DB and storage
    deleted = client.delete(f"/api/v1/missions/{mission_id}", headers=operator_headers)
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/missions/{mission_id}", headers=operator_headers).status_code == 404
