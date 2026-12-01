"""Tests for vision frame sampling, multi-object tracking, and pipeline execution."""

from __future__ import annotations

import hashlib
from pathlib import Path

import cv2
import numpy as np
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.db.database import build_engine, init_db
from app.db.models import Detection, Mission, ProcessingJob, UploadedFile
from app.services.pipeline import execute_processing_job
from app.services.storage import validate_video_file
from app.services.vision import (
    MotionAwareIoUTracker,
    RawDetection,
    is_near_duplicate_frame,
)
from tests.conftest import make_synthetic_mp4


class _DeterministicTestDetector:
    """Test double that tracks the bright moving rectangle in make_synthetic_mp4."""

    backend_name = "test-detector"
    device_name = "cpu"
    source_label = "test_rect_detector"

    def detect(self, frame_bgr: np.ndarray, conf_threshold: float, iou_threshold: float) -> list[RawDetection]:
        # Locate bright object pixels (BGR > 150 on blue channel)
        mask = frame_bgr[:, :, 0] > 150
        ys, xs = np.where(mask)
        if len(xs) == 0:
            return []
        return [
            RawDetection(
                object_class="person",
                raw_model_class="person",
                confidence=0.91,
                bbox_x1=float(xs.min()),
                bbox_y1=float(ys.min()),
                bbox_x2=float(xs.max()),
                bbox_y2=float(ys.max()),
            )
        ]


def test_duplicate_frame_skipper_and_tracker() -> None:
    frame_a = np.full((240, 320, 3), 50, dtype=np.uint8)
    frame_b = frame_a.copy()
    frame_c = frame_a.copy()
    cv2.rectangle(frame_c, (40, 40), (140, 180), (240, 240, 240), -1)

    dup1, thumb1 = is_near_duplicate_frame(None, frame_a, mad_threshold=2.0)
    assert dup1 is False
    dup2, _ = is_near_duplicate_frame(thumb1, frame_b, mad_threshold=2.0)
    assert dup2 is True
    dup3, _ = is_near_duplicate_frame(thumb1, frame_c, mad_threshold=2.0)
    assert dup3 is False

    tracker = MotionAwareIoUTracker(iou_threshold=0.18, max_missed=3)
    t1 = tracker.update([RawDetection("person", "person", 0.9, 50, 80, 90, 160)])
    t2 = tracker.update([RawDetection("person", "person", 0.88, 60, 80, 100, 160)])
    t3 = tracker.update(
        [
            RawDetection("person", "person", 0.87, 70, 80, 110, 160),
            RawDetection("car", "car", 0.82, 180, 120, 260, 180),
        ]
    )
    assert t1[0].track_id == 1
    assert t2[0].track_id == 1
    assert t3[0].track_id == 1
    assert t3[1].track_id == 2
    assert tracker.unique_tracks_count == 2


def test_pipeline_preserves_original_video_and_creates_annotated_copy(
    test_settings: Settings,
    tmp_path: Path,
) -> None:
    engine = build_engine(test_settings.database_url)
    init_db(target_engine=engine)
    session_cls = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    mission_dir = test_settings.storage_dir / "m1"
    mission_dir.mkdir(parents=True, exist_ok=True)
    vid_path = make_synthetic_mp4(mission_dir / "f1.mp4", frames=12, fps=6.0)
    orig_sha = hashlib.sha256(vid_path.read_bytes()).hexdigest()
    vid_meta = validate_video_file(vid_path)

    with session_cls() as db:
        mission = Mission(id="m1", name="Test Mission", disaster_type="flood", location_name="Test")
        db.add(mission)
        db.flush()
        uf = UploadedFile(
            id="f1",
            mission_id="m1",
            file_kind="video",
            original_filename="clip.mp4",
            stored_path="m1/f1.mp4",
            mime_type="video/mp4",
            size_bytes=vid_path.stat().st_size,
            sha256=orig_sha,
            metadata_json=vid_meta,
            data_origin="real_upload",
        )
        db.add(uf)
        db.flush()
        job = ProcessingJob(id="j1", mission_id="m1", video_file_id="f1")
        db.add(job)
        db.commit()

        done_job = execute_processing_job(
            db=db,
            job_id="j1",
            settings=test_settings,
            detector=_DeterministicTestDetector(),
            sample_fps=3.0,
        )
        assert done_job.status == "completed"
        assert done_job.stage == "completed"
        assert done_job.detections_count >= 4
        assert done_job.unique_tracks_count == 1
        assert done_job.ungeoreferenced_count == done_job.detections_count

        refreshed_file = db.get(UploadedFile, "f1")
        assert refreshed_file is not None and refreshed_file.annotated_path is not None
        ann_path = test_settings.storage_dir / refreshed_file.annotated_path
        assert ann_path.exists() and ann_path.stat().st_size > 0
        # Original file must remain byte-for-byte untouched
        assert hashlib.sha256(vid_path.read_bytes()).hexdigest() == orig_sha

        dets = db.query(Detection).filter(Detection.mission_id == "m1").all()
        assert len(dets) == done_job.detections_count
        assert all(d.georeferencing_status == "ungeoreferenced" for d in dets)
        assert all(d.latitude is None and d.longitude is None for d in dets)

    engine.dispose()
