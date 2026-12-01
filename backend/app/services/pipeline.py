"""Background processing pipeline: sample frames -> detect -> track -> georeference -> render annotated media."""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import cv2
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.db.database import SessionLocal
from app.db.models import Detection, Mission, ProcessingJob, TelemetryPoint, UploadedFile
from app.services.georeferencing import (
    CameraCalibration,
    calibration_from_dict,
    default_pinhole_calibration,
    georeference_pixel,
)
from app.services.storage import resolve_storage_path
from app.services.telemetry import interpolate_telemetry
from app.services.vision import (
    MotionAwareIoUTracker,
    ObjectDetector,
    build_detector,
    draw_frame_annotations,
    is_near_duplicate_frame,
    open_browser_playable_writer,
)

logger = logging.getLogger(__name__)

_PIPELINE_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="meetpu-pipeline")


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _append_log(job: ProcessingJob, stage: str, message: str) -> None:
    logs = list(job.logs_json or [])
    logs.append(
        {
            "timestamp": _utcnow().isoformat(),
            "stage": stage,
            "message": message,
        }
    )
    job.logs_json = logs


def submit_processing_job(
    job_id: str,
    settings: Settings | None = None,
    bind_engine: Any = None,
) -> None:
    """Queue a job in the bounded background worker pool."""
    cfg = settings or get_settings()
    _PIPELINE_EXECUTOR.submit(run_job_with_session, job_id, cfg, bind_engine)


def run_job_with_session(
    job_id: str,
    settings: Settings,
    bind_engine: Any = None,
) -> None:
    """Thread entry point creating an isolated SQLAlchemy session."""
    if bind_engine is not None:
        factory = sessionmaker(bind=bind_engine, autoflush=False, autocommit=False, expire_on_commit=False)
        db = factory()
    else:
        db = SessionLocal()
    try:
        execute_processing_job(db=db, job_id=job_id, settings=settings)
    finally:
        db.close()


def _resolve_calibration(
    db: Session,
    calibration_file_id: str | None,
    width: int,
    height: int,
) -> CameraCalibration:
    if calibration_file_id:
        calib_file = db.get(UploadedFile, calibration_file_id)
        if calib_file and calib_file.metadata_json:
            return calibration_from_dict(calib_file.metadata_json, width=width, height=height)
    return default_pinhole_calibration(image_width=width, image_height=height)


def execute_processing_job(
    db: Session,
    job_id: str,
    settings: Settings,
    detector: ObjectDetector | None = None,
    preferred_backend: str = "auto",
    sample_fps: float = 2.0,
    conf_threshold: float = 0.28,
    allow_nadir_fallback: bool = True,
) -> ProcessingJob:
    """Execute the full Vision -> Tracking -> Georeferencing -> Annotated Video pipeline synchronously."""
    job = db.get(ProcessingJob, job_id)
    if job is None:
        raise ValueError(f"ProcessingJob '{job_id}' not found.")

    mission = db.get(Mission, job.mission_id)
    media_file = db.get(UploadedFile, job.video_file_id) if job.video_file_id else None
    if mission is None or media_file is None:
        job.status = "failed"
        job.stage = "failed"
        job.error_message = "Mission or source media file missing."
        _append_log(job, "failed", job.error_message)
        db.commit()
        return job

    try:
        job.status = "running"
        job.stage = "extracting_frames"
        job.started_at = _utcnow()
        mission.status = "processing"
        _append_log(job, "extracting_frames", f"Starting pipeline on '{media_file.original_filename}'.")
        db.commit()

        media_path = resolve_storage_path(media_file.stored_path, settings)
        if not media_path.exists():
            raise FileNotFoundError(f"Stored media file missing on disk: {media_file.stored_path}")

        # Load telemetry points if attached
        telemetry_points: list[TelemetryPoint] = []
        if job.telemetry_file_id:
            telemetry_points = list(
                db.scalars(
                    select(TelemetryPoint)
                    .where(TelemetryPoint.file_id == job.telemetry_file_id)
                    .order_by(TelemetryPoint.timestamp_sec.asc())
                ).all()
            )
            _append_log(
                job,
                "extracting_frames",
                f"Loaded {len(telemetry_points)} telemetry samples for timestamp alignment.",
            )
        else:
            _append_log(
                job,
                "extracting_frames",
                "No telemetry file attached; detections will be marked 'ungeoreferenced'.",
            )
        db.commit()

        if detector is None:
            detector = build_detector(settings=settings, preferred_backend=preferred_backend)

        job.vision_backend = detector.backend_name
        job.inference_device = detector.device_name
        job.stage = "detecting_tracking"
        _append_log(
            job,
            "detecting_tracking",
            f"Loaded {detector.backend_name} detector on device '{detector.device_name}' ({detector.source_label}).",
        )
        db.commit()

        data_origin = "demo_mode_real_model_output" if mission.is_demo else "real_model_output"

        if media_file.file_kind == "image":
            _process_single_image(
                db=db,
                job=job,
                mission=mission,
                media_file=media_file,
                media_path=media_path,
                telemetry_points=telemetry_points,
                detector=detector,
                settings=settings,
                conf_threshold=conf_threshold,
                allow_nadir_fallback=allow_nadir_fallback,
                data_origin=data_origin,
            )
        else:
            _process_video(
                db=db,
                job=job,
                mission=mission,
                media_file=media_file,
                media_path=media_path,
                telemetry_points=telemetry_points,
                detector=detector,
                settings=settings,
                sample_fps=sample_fps,
                conf_threshold=conf_threshold,
                allow_nadir_fallback=allow_nadir_fallback,
                data_origin=data_origin,
            )

        job.status = "completed"
        job.stage = "completed"
        job.completed_at = _utcnow()
        mission.status = "completed"
        _append_log(
            job,
            "completed",
            (
                f"Completed: {job.detections_count} detections across {job.unique_tracks_count} unique tracks "
                f"({job.georeferenced_count} georeferenced, {job.approximate_count} approximate, "
                f"{job.ungeoreferenced_count} ungeoreferenced)."
            ),
        )
        db.commit()
        return job

    except Exception as exc:
        logger.exception("Processing job %s failed", job_id)
        db.rollback()
        job = db.get(ProcessingJob, job_id) or job
        mission = db.get(Mission, job.mission_id) or mission
        job.status = "failed"
        job.stage = "failed"
        job.error_message = str(exc)
        job.completed_at = _utcnow()
        if mission:
            mission.status = "failed"
        _append_log(job, "failed", f"Pipeline failed: {exc}")
        db.commit()
        return job


def _process_single_image(
    db: Session,
    job: ProcessingJob,
    mission: Mission,
    media_file: UploadedFile,
    media_path: Path,
    telemetry_points: list[TelemetryPoint],
    detector: ObjectDetector,
    settings: Settings,
    conf_threshold: float,
    allow_nadir_fallback: bool,
    data_origin: str,
) -> None:
    frame = cv2.imread(str(media_path))
    if frame is None:
        raise ValueError("Failed to read uploaded image with OpenCV.")
    height, width = frame.shape[:2]
    calib = _resolve_calibration(db, job.calibration_file_id, width, height)

    job.total_frames = 1
    job.sampled_frames = 1
    t0 = time.perf_counter()
    raw_dets = detector.detect(frame, conf_threshold=conf_threshold, iou_threshold=settings.vision_iou_threshold)
    inf_ms = (time.perf_counter() - t0) * 1000.0
    job.frames_processed = 1
    job.avg_inference_ms = round(inf_ms, 2)
    job.stage = "georeferencing"
    db.commit()

    tel, tel_err = interpolate_telemetry(telemetry_points, target_sec=0.0)
    db.execute(delete(Detection).where(Detection.file_id == media_file.id))

    rendered_anns: list[dict[str, Any]] = []
    georef_ok = approx_ok = ungeoref_ok = 0

    for idx, det in enumerate(raw_dets, start=1):
        ax = (det.bbox_x1 + det.bbox_x2) / 2.0
        ay = det.bbox_y2
        gres = georeference_pixel(
            pixel_x=ax,
            pixel_y=ay,
            telemetry=tel,
            calib=calib,
            allow_nadir_fallback=allow_nadir_fallback,
        )
        if tel_err and gres.status == "ungeoreferenced":
            gres.note = f"{gres.note} ({tel_err})" if gres.note else tel_err

        if gres.status == "georeferenced":
            georef_ok += 1
        elif gres.status == "approximate":
            approx_ok += 1
        else:
            ungeoref_ok += 1

        row = Detection(
            mission_id=mission.id,
            job_id=job.id,
            file_id=media_file.id,
            track_id=idx,
            object_class=det.object_class,
            raw_model_class=det.raw_model_class,
            confidence=det.confidence,
            bbox_x1=det.bbox_x1,
            bbox_y1=det.bbox_y1,
            bbox_x2=det.bbox_x2,
            bbox_y2=det.bbox_y2,
            pixel_anchor_x=ax,
            pixel_anchor_y=ay,
            frame_index=0,
            timestamp_sec=0.0,
            timestamp_utc=tel.get("timestamp_utc") if tel else None,
            image_width=width,
            image_height=height,
            latitude=gres.latitude,
            longitude=gres.longitude,
            altitude_m=gres.altitude_m,
            slant_range_m=gres.slant_range_m,
            georeferencing_status=gres.status,
            georeferencing_note=gres.note,
            missing_metadata_json=gres.missing_metadata,
            drone_lat=tel.get("latitude") if tel else None,
            drone_lon=tel.get("longitude") if tel else None,
            drone_alt_m=tel.get("altitude_m") if tel else None,
            source=detector.source_label,
            data_origin=data_origin,
        )
        db.add(row)
        rendered_anns.append(
            {
                "track_id": idx,
                "object_class": det.object_class,
                "confidence": det.confidence,
                "bbox_x1": det.bbox_x1,
                "bbox_y1": det.bbox_y1,
                "bbox_x2": det.bbox_x2,
                "bbox_y2": det.bbox_y2,
                "pixel_anchor_x": ax,
                "pixel_anchor_y": ay,
                "latitude": gres.latitude,
                "longitude": gres.longitude,
                "georeferencing_status": gres.status,
            }
        )

    annotated_img = draw_frame_annotations(
        frame_bgr=frame,
        frame_idx=0,
        timestamp_sec=0.0,
        annotations=rendered_anns,
        telemetry=tel,
        unique_tracks_so_far=len(rendered_anns),
        is_demo=mission.is_demo,
    )
    out_path = media_path.with_name(f"{media_file.id}_annotated.png")
    cv2.imwrite(str(out_path), annotated_img)
    media_file.annotated_path = out_path.relative_to(settings.storage_dir).as_posix()

    job.detections_count = len(raw_dets)
    job.unique_tracks_count = len(raw_dets)
    job.georeferenced_count = georef_ok
    job.approximate_count = approx_ok
    job.ungeoreferenced_count = ungeoref_ok
    db.commit()


def _process_video(
    db: Session,
    job: ProcessingJob,
    mission: Mission,
    media_file: UploadedFile,
    media_path: Path,
    telemetry_points: list[TelemetryPoint],
    detector: ObjectDetector,
    settings: Settings,
    sample_fps: float,
    conf_threshold: float,
    allow_nadir_fallback: bool,
    data_origin: str,
) -> None:
    cap = cv2.VideoCapture(str(media_path))
    if not cap.isOpened():
        raise ValueError("Unable to open video file for processing.")

    try:
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
        if fps <= 0.0:
            fps = 30.0
        reported_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        job.total_frames = reported_frames
        calib = _resolve_calibration(db, job.calibration_file_id, width, height)

        stride = max(1, round(fps / max(0.25, sample_fps)))
        tracker = MotionAwareIoUTracker(iou_threshold=0.18, max_missed=4)
        prev_thumb = None

        per_frame_annotations: dict[int, list[dict[str, Any]]] = {}
        per_frame_telemetry: dict[int, dict[str, Any] | None] = {}
        inference_times_ms: list[float] = []
        detection_rows: list[Detection] = []

        georef_ok = approx_ok = ungeoref_ok = 0
        sampled_count = 0
        skipped_dup = 0
        frame_idx = 0

        while True:
            ok, frame = cap.read()
            if not ok or frame is None:
                break

            if frame_idx % stride == 0:
                is_dup, thumb = is_near_duplicate_frame(
                    prev_thumb, frame, mad_threshold=settings.vision_duplicate_mad_threshold
                )
                if is_dup:
                    skipped_dup += 1
                else:
                    prev_thumb = thumb
                    sampled_count += 1
                    timestamp_sec = frame_idx / fps

                    t0 = time.perf_counter()
                    raw_dets = detector.detect(
                        frame,
                        conf_threshold=conf_threshold,
                        iou_threshold=settings.vision_iou_threshold,
                    )
                    inference_times_ms.append((time.perf_counter() - t0) * 1000.0)
                    tracked = tracker.update(raw_dets)

                    tel, tel_err = interpolate_telemetry(telemetry_points, target_sec=timestamp_sec)
                    per_frame_telemetry[frame_idx] = tel
                    frame_anns: list[dict[str, Any]] = []

                    for td in tracked:
                        ax = (td.bbox_x1 + td.bbox_x2) / 2.0
                        ay = td.bbox_y2
                        gres = georeference_pixel(
                            pixel_x=ax,
                            pixel_y=ay,
                            telemetry=tel,
                            calib=calib,
                            allow_nadir_fallback=allow_nadir_fallback,
                        )
                        if tel_err and gres.status == "ungeoreferenced" and tel is None:
                            gres.note = f"Telemetry unavailable at t={timestamp_sec:.2f}s ({tel_err})."

                        if gres.status == "georeferenced":
                            georef_ok += 1
                        elif gres.status == "approximate":
                            approx_ok += 1
                        else:
                            ungeoref_ok += 1

                        detection_rows.append(
                            Detection(
                                mission_id=mission.id,
                                job_id=job.id,
                                file_id=media_file.id,
                                track_id=td.track_id,
                                object_class=td.object_class,
                                raw_model_class=td.raw_model_class,
                                confidence=td.confidence,
                                bbox_x1=td.bbox_x1,
                                bbox_y1=td.bbox_y1,
                                bbox_x2=td.bbox_x2,
                                bbox_y2=td.bbox_y2,
                                pixel_anchor_x=ax,
                                pixel_anchor_y=ay,
                                frame_index=frame_idx,
                                timestamp_sec=round(timestamp_sec, 4),
                                timestamp_utc=tel.get("timestamp_utc") if tel else None,
                                image_width=width,
                                image_height=height,
                                latitude=gres.latitude,
                                longitude=gres.longitude,
                                altitude_m=gres.altitude_m,
                                slant_range_m=gres.slant_range_m,
                                georeferencing_status=gres.status,
                                georeferencing_note=gres.note,
                                missing_metadata_json=gres.missing_metadata,
                                drone_lat=tel.get("latitude") if tel else None,
                                drone_lon=tel.get("longitude") if tel else None,
                                drone_alt_m=tel.get("altitude_m") if tel else None,
                                source=detector.source_label,
                                data_origin=data_origin,
                            )
                        )
                        frame_anns.append(
                            {
                                "track_id": td.track_id,
                                "object_class": td.object_class,
                                "confidence": td.confidence,
                                "bbox_x1": td.bbox_x1,
                                "bbox_y1": td.bbox_y1,
                                "bbox_x2": td.bbox_x2,
                                "bbox_y2": td.bbox_y2,
                                "pixel_anchor_x": ax,
                                "pixel_anchor_y": ay,
                                "latitude": gres.latitude,
                                "longitude": gres.longitude,
                                "georeferencing_status": gres.status,
                            }
                        )

                    per_frame_annotations[frame_idx] = frame_anns

                # Update live progress every few sampled frames
                if sampled_count % 5 == 0:
                    job.frames_processed = frame_idx + 1
                    job.sampled_frames = sampled_count
                    job.skipped_duplicates = skipped_dup
                    db.commit()

            frame_idx += 1

        actual_total_frames = frame_idx
        job.total_frames = actual_total_frames
        job.frames_processed = actual_total_frames
        job.sampled_frames = sampled_count
        job.skipped_duplicates = skipped_dup
        job.avg_inference_ms = (
            round(sum(inference_times_ms) / len(inference_times_ms), 2) if inference_times_ms else 0.0
        )

        # Persist detections atomically for this file
        job.stage = "georeferencing"
        _append_log(
            job,
            "georeferencing",
            f"Saving {len(detection_rows)} tracked detections ({tracker.unique_tracks_count} unique tracks).",
        )
        db.commit()

        db.execute(delete(Detection).where(Detection.file_id == media_file.id))
        db.add_all(detection_rows)

        # Render annotated video copy (never altering original upload)
        job.stage = "rendering_video"
        _append_log(job, "rendering_video", "Rendering annotated video copy with overlays.")
        db.commit()

        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        base_out = media_path.with_name(f"{media_file.id}_annotated")
        writer, out_path, out_mime = open_browser_playable_writer(base_out, fps=fps, width=width, height=height)

        try:
            latest_anns: list[dict[str, Any]] = []
            latest_tel: dict[str, Any] | None = None
            render_idx = 0
            while True:
                ok, frame = cap.read()
                if not ok or frame is None:
                    break
                if render_idx in per_frame_annotations:
                    latest_anns = per_frame_annotations[render_idx]
                    latest_tel = per_frame_telemetry.get(render_idx)
                elif latest_tel is None and telemetry_points:
                    latest_tel, _ = interpolate_telemetry(telemetry_points, target_sec=render_idx / fps)

                annotated_frame = draw_frame_annotations(
                    frame_bgr=frame,
                    frame_idx=render_idx,
                    timestamp_sec=render_idx / fps,
                    annotations=latest_anns,
                    telemetry=latest_tel,
                    unique_tracks_so_far=tracker.unique_tracks_count,
                    is_demo=mission.is_demo,
                )
                writer.write(annotated_frame)
                render_idx += 1
        finally:
            writer.release()

        media_file.annotated_path = out_path.relative_to(settings.storage_dir).as_posix()
        meta = dict(media_file.metadata_json or {})
        meta["annotated_mime_type"] = out_mime
        media_file.metadata_json = meta

        job.detections_count = len(detection_rows)
        job.unique_tracks_count = tracker.unique_tracks_count
        job.georeferenced_count = georef_ok
        job.approximate_count = approx_ok
        job.ungeoreferenced_count = ungeoref_ok
        db.commit()
    finally:
        cap.release()
