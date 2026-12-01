"""Processing job schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class JobStartRequest(BaseModel):
    video_file_id: str | None = None
    telemetry_file_id: str | None = None
    calibration_file_id: str | None = None
    sample_fps: float = Field(default=2.0, gt=0.0, le=30.0)
    conf_threshold: float = Field(default=0.28, ge=0.05, le=0.95)
    allow_nadir_fallback: bool = Field(
        default=True,
        description=(
            "If orientation angles are missing, allow approximate nadir georeferencing flagged as 'approximate'."
        ),
    )
    preferred_backend: str = Field(default="auto", pattern="^(auto|onnx|ultralytics)$")


class ProcessingJobResponse(BaseModel):
    id: str
    mission_id: str
    video_file_id: str | None
    telemetry_file_id: str | None
    calibration_file_id: str | None
    status: str
    stage: str
    total_frames: int
    sampled_frames: int
    skipped_duplicates: int
    frames_processed: int
    detections_count: int
    unique_tracks_count: int
    georeferenced_count: int
    approximate_count: int
    ungeoreferenced_count: int
    vision_backend: str
    inference_device: str
    avg_inference_ms: float | None
    error_message: str | None
    logs_json: list[dict[str, Any]]
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}
