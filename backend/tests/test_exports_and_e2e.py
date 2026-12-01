"""End-to-end API integration tests: upload -> detect -> georeference -> GeoJSON/CSV export."""

from __future__ import annotations

import csv
import io
import json
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.services import pipeline as pipeline_mod
from tests.conftest import make_synthetic_mp4
from tests.test_vision_pipeline import _DeterministicTestDetector


def test_full_vertical_slice_e2e_and_exports(
    client: TestClient,
    operator_headers: dict[str, str],
    tmp_path: Path,
    monkeypatch,
) -> None:
    # Patch detector builder so API E2E runs fast & deterministically without downloading weights
    monkeypatch.setattr(
        pipeline_mod,
        "build_detector",
        lambda settings, preferred_backend="auto": _DeterministicTestDetector(),
    )

    # 1. Create mission
    m_resp = client.post(
        "/api/v1/missions",
        json={"name": "Adyar E2E Slice", "disaster_type": "flood", "location_name": "Chennai"},
        headers=operator_headers,
    )
    assert m_resp.status_code == 201
    mission_id = m_resp.json()["id"]

    # 2. Upload video
    vid = make_synthetic_mp4(tmp_path / "uav.mp4", frames=10, fps=5.0, width=320, height=240)
    with vid.open("rb") as fp:
        vid_up = client.post(
            f"/api/v1/missions/{mission_id}/uploads/video",
            files={"file": ("uav.mp4", fp, "video/mp4")},
            headers=operator_headers,
        )
    assert vid_up.status_code == 201
    video_file_id = vid_up.json()["id"]

    # 3. Upload telemetry CSV
    tel_csv = (
        b"timestamp_sec,latitude,longitude,altitude_agl_m,yaw_deg,gimbal_pitch_deg\n"
        b"0.0,13.0068,80.2570,85.0,20.0,-60.0\n"
        b"2.5,13.0072,80.2573,85.0,20.0,-60.0\n"
    )
    tel_up = client.post(
        f"/api/v1/missions/{mission_id}/uploads/telemetry",
        files={"file": ("flight.csv", tel_csv, "text/csv")},
        headers=operator_headers,
    )
    assert tel_up.status_code == 201

    # 4. Upload camera calibration JSON
    calib_json = json.dumps(
        {
            "fx": 300.0,
            "fy": 300.0,
            "cx": 160.0,
            "cy": 120.0,
            "image_width": 320,
            "image_height": 240,
            "gimbal_mode": "absolute_ned",
        }
    ).encode("utf-8")
    cal_up = client.post(
        f"/api/v1/missions/{mission_id}/uploads/camera_calibration",
        files={"file": ("cam.json", calib_json, "application/json")},
        headers=operator_headers,
    )
    assert cal_up.status_code == 201

    # 5. Start background job and poll until completed
    job_resp = client.post(
        f"/api/v1/missions/{mission_id}/jobs",
        json={"sample_fps": 2.5},
        headers=operator_headers,
    )
    assert job_resp.status_code == 202
    job_id = job_resp.json()["id"]

    job_data = None
    for _ in range(50):
        poll = client.get(f"/api/v1/jobs/{job_id}", headers=operator_headers)
        assert poll.status_code == 200
        job_data = poll.json()
        if job_data["status"] in {"completed", "failed"}:
            break
        time.sleep(0.1)

    assert job_data is not None
    assert job_data["status"] == "completed"
    assert job_data["detections_count"] >= 3
    assert job_data["georeferenced_count"] == job_data["detections_count"]

    # 6. Check detections & summary endpoints
    dets_resp = client.get(f"/api/v1/missions/{mission_id}/detections", headers=operator_headers)
    assert dets_resp.status_code == 200
    dets = dets_resp.json()
    assert len(dets) == job_data["detections_count"]
    assert all(d["georeferencing_status"] == "georeferenced" for d in dets)

    sum_resp = client.get(f"/api/v1/missions/{mission_id}/detections/summary", headers=operator_headers)
    assert sum_resp.status_code == 200
    assert sum_resp.json()["unique_people_tracks"] == 1

    # 7. Export GeoJSON (valid RFC 7946 FeatureCollection)
    geojson_resp = client.get(f"/api/v1/missions/{mission_id}/export/geojson", headers=operator_headers)
    assert geojson_resp.status_code == 200
    fc = geojson_resp.json()
    assert fc["type"] == "FeatureCollection"
    assert len(fc["features"]) == len(dets)
    for feat in fc["features"]:
        assert feat["geometry"]["type"] == "Point"
        lon, lat = feat["geometry"]["coordinates"][:2]
        assert 79.0 < lon < 81.0
        assert 12.0 < lat < 14.0
        assert feat["properties"]["object_class"] == "person"
        assert feat["properties"]["georeferencing_status"] == "georeferenced"

    # 8. Export CSV
    csv_resp = client.get(f"/api/v1/missions/{mission_id}/export/csv", headers=operator_headers)
    assert csv_resp.status_code == 200
    rows = list(csv.DictReader(io.StringIO(csv_resp.text)))
    assert len(rows) == len(dets)
    assert rows[0]["object_class"] == "person"
    assert float(rows[0]["latitude"]) > 12.0

    # 9. Stream annotated video with HTTP Range header (206 Partial Content)
    tok_resp = client.get(
        f"/api/v1/uploads/{video_file_id}/stream-token?kind=annotated",
        headers=operator_headers,
    )
    assert tok_resp.status_code == 200
    range_resp = client.get(
        tok_resp.json()["stream_url"],
        headers={"Range": "bytes=0-255"},
    )
    assert range_resp.status_code == 206
    assert "Content-Range" in range_resp.headers
