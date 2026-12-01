"""Integration test for DEMO MODE dataset using real YOLO / ONNX inference when weights are present."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import PROJECT_ROOT, Settings


def test_demo_mission_pipeline_with_real_detector(
    client: TestClient,
    operator_headers: dict[str, str],
    test_settings: Settings,
) -> None:
    onnx_src = PROJECT_ROOT / "data" / "models" / "yolov8n.onnx"
    pt_src = PROJECT_ROOT / "data" / "models" / "yolov8n.pt"
    if not onnx_src.exists() and not pt_src.exists():
        pytest.skip("Model weights not prepared in data/models/; run backend/scripts/prepare_models.py.")

    # Point test settings directly at the cached model weights (read-only)
    if onnx_src.exists():
        test_settings.yolo_onnx_path = onnx_src
    if pt_src.exists():
        (test_settings.models_dir / pt_src.name).write_bytes(pt_src.read_bytes())

    resp = client.post("/api/v1/missions/demo", headers=operator_headers)
    assert resp.status_code == 201
    payload = resp.json()
    mission = payload["mission"]
    job = payload["job"]
    assert mission["is_demo"] is True

    import time

    job_id = job["id"]
    final_job = None
    for _ in range(120):
        poll = client.get(f"/api/v1/jobs/{job_id}", headers=operator_headers)
        assert poll.status_code == 200
        final_job = poll.json()
        if final_job["status"] in {"completed", "failed"}:
            break
        time.sleep(0.25)

    assert final_job is not None
    assert final_job["status"] == "completed", f"Job failed: {final_job.get('error_message')}"
    assert final_job["detections_count"] > 0
    assert final_job["georeferenced_count"] > 0

    dets = client.get(f"/api/v1/missions/{mission['id']}/detections", headers=operator_headers).json()
    assert any(d["object_class"] == "person" for d in dets)
    assert any(d["object_class"] == "bus" for d in dets)
    assert all(d["data_origin"] == "demo_mode_real_model_output" for d in dets)
