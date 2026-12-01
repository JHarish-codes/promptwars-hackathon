"""DEMO MODE loader: creates a clearly labeled demo mission from sample_data/ and runs real inference."""

from __future__ import annotations

import hashlib
import json
import shutil
import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import Mission, ProcessingJob, TelemetryPoint, UploadedFile
from app.schemas.upload import CameraCalibrationSchema
from app.services.pipeline import submit_processing_job
from app.services.storage import validate_video_file
from app.services.telemetry import parse_csv_telemetry


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fp:
        while chunk := fp.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def create_demo_mission_and_start(
    db: Session,
    username: str,
    settings: Settings,
    run_async: bool = True,
) -> tuple[Mission, ProcessingJob]:
    """
    Create a clearly marked DEMO MODE mission using sample_data/ files,
    copying them cleanly into mission storage and launching the real vision + georeferencing pipeline.
    """
    sample_dir = settings.sample_data_dir
    video_src = sample_dir / "demo_uav_flight.mp4"
    telemetry_src = sample_dir / "demo_telemetry.csv"
    calib_src = sample_dir / "demo_camera.json"

    if not video_src.exists() or not telemetry_src.exists() or not calib_src.exists():
        raise FileNotFoundError(
            "Sample dataset files not found in sample_data/. Run sample_data/generate_sample.py first."
        )

    mission = Mission(
        name="DEMO: Adyar Flood Zone UAV Recon",
        disaster_type="flood",
        location_name="Adyar Estuary, Chennai (Simulated UAV Flight)",
        center_lat=13.0068,
        center_lon=80.2570,
        description=(
            "DEMO MODE: Simulated UAV GPS/gimbal flight over sample imagery. "
            "Object detections, tracking, and georeferencing are computed live by the real pipeline."
        ),
        is_demo=True,
        status="created",
        created_by=username,
    )
    db.add(mission)
    db.flush()

    mission_dir = settings.storage_dir / mission.id
    mission_dir.mkdir(parents=True, exist_ok=True)

    # 1. Copy demo video
    video_id = str(uuid.uuid4())
    video_dst = mission_dir / f"{video_id}.mp4"
    shutil.copy2(video_src, video_dst)
    video_meta = validate_video_file(video_dst)
    video_meta["demo_note"] = "Sample aerial flyover video rendered from public-domain sample imagery."
    video_row = UploadedFile(
        id=video_id,
        mission_id=mission.id,
        file_kind="video",
        original_filename="demo_uav_flight.mp4",
        stored_path=video_dst.relative_to(settings.storage_dir).as_posix(),
        mime_type="video/mp4",
        size_bytes=video_dst.stat().st_size,
        sha256=_sha256_file(video_dst),
        metadata_json=video_meta,
        data_origin="demo_mode",
    )
    db.add(video_row)

    # 2. Copy & parse demo telemetry CSV
    tel_id = str(uuid.uuid4())
    tel_dst = mission_dir / f"{tel_id}.csv"
    shutil.copy2(telemetry_src, tel_dst)
    tel_parsed = parse_csv_telemetry(tel_dst.read_bytes())
    tel_row = UploadedFile(
        id=tel_id,
        mission_id=mission.id,
        file_kind="telemetry_csv",
        original_filename="demo_telemetry.csv",
        stored_path=tel_dst.relative_to(settings.storage_dir).as_posix(),
        mime_type="text/csv",
        size_bytes=tel_dst.stat().st_size,
        sha256=_sha256_file(tel_dst),
        metadata_json={
            "source_format": tel_parsed.source_format,
            "point_count": len(tel_parsed.points),
            "duration_sec": round(tel_parsed.duration_sec, 3),
            "has_gps": tel_parsed.has_gps,
            "has_altitude": tel_parsed.has_altitude,
            "has_orientation": tel_parsed.has_orientation,
            "missing_fields": tel_parsed.missing_fields,
            "warnings": tel_parsed.warnings,
            "demo_note": "Simulated UAV flight log over Adyar, Chennai.",
        },
        data_origin="demo_mode",
    )
    db.add(tel_row)
    db.flush()

    db.add_all(
        [
            TelemetryPoint(
                mission_id=mission.id,
                file_id=tel_row.id,
                seq_index=pt.seq_index,
                timestamp_sec=pt.timestamp_sec,
                timestamp_utc=pt.timestamp_utc,
                latitude=pt.latitude,
                longitude=pt.longitude,
                altitude_m=pt.altitude_m,
                altitude_ref=pt.altitude_ref,
                ground_elev_m=pt.ground_elev_m,
                yaw_deg=pt.yaw_deg,
                pitch_deg=pt.pitch_deg,
                roll_deg=pt.roll_deg,
                gimbal_yaw_deg=pt.gimbal_yaw_deg,
                gimbal_pitch_deg=pt.gimbal_pitch_deg,
                gimbal_roll_deg=pt.gimbal_roll_deg,
                gimbal_mode=pt.gimbal_mode,
                source_format=pt.source_format,
            )
            for pt in tel_parsed.points
        ]
    )

    # 3. Copy demo camera calibration JSON
    calib_id = str(uuid.uuid4())
    calib_dst = mission_dir / f"{calib_id}.json"
    shutil.copy2(calib_src, calib_dst)
    calib_parsed = CameraCalibrationSchema(**json.loads(calib_dst.read_text(encoding="utf-8")))
    calib_row = UploadedFile(
        id=calib_id,
        mission_id=mission.id,
        file_kind="camera_calibration",
        original_filename="demo_camera.json",
        stored_path=calib_dst.relative_to(settings.storage_dir).as_posix(),
        mime_type="application/json",
        size_bytes=calib_dst.stat().st_size,
        sha256=_sha256_file(calib_dst),
        metadata_json=calib_parsed.model_dump(),
        data_origin="demo_mode",
    )
    db.add(calib_row)
    db.flush()

    job = ProcessingJob(
        mission_id=mission.id,
        video_file_id=video_row.id,
        telemetry_file_id=tel_row.id,
        calibration_file_id=calib_row.id,
        status="queued",
        stage="queued",
        logs_json=[],
    )
    db.add(job)
    db.commit()
    db.refresh(mission)
    db.refresh(job)

    if run_async:
        submit_processing_job(job.id, settings=settings, bind_engine=db.get_bind())

    return mission, job
