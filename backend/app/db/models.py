"""ORM models for MEETPU AI (Phases 1-3 vertical slice)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.database import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _uuid_str() -> str:
    return str(uuid.uuid4())


class Mission(Base):
    __tablename__ = "missions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    disaster_type: Mapped[str] = mapped_column(String(40), default="flood", nullable=False)
    location_name: Mapped[str] = mapped_column(String(200), nullable=False)
    center_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    center_lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="created", nullable=False)
    created_by: Mapped[str] = mapped_column(String(80), default="operator", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    files: Mapped[list[UploadedFile]] = relationship(back_populates="mission", cascade="all, delete-orphan")
    jobs: Mapped[list[ProcessingJob]] = relationship(back_populates="mission", cascade="all, delete-orphan")
    detections: Mapped[list[Detection]] = relationship(back_populates="mission", cascade="all, delete-orphan")


class UploadedFile(Base):
    __tablename__ = "uploaded_files"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    mission_id: Mapped[str] = mapped_column(String(36), ForeignKey("missions.id", ondelete="CASCADE"), index=True)
    file_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_path: Mapped[str] = mapped_column(String(500), nullable=False)
    annotated_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    mime_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    data_origin: Mapped[str] = mapped_column(String(32), default="real_upload", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    mission: Mapped[Mission] = relationship(back_populates="files")
    telemetry_points: Mapped[list[TelemetryPoint]] = relationship(back_populates="file", cascade="all, delete-orphan")


class TelemetryPoint(Base):
    __tablename__ = "telemetry_points"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mission_id: Mapped[str] = mapped_column(String(36), ForeignKey("missions.id", ondelete="CASCADE"), index=True)
    file_id: Mapped[str] = mapped_column(String(36), ForeignKey("uploaded_files.id", ondelete="CASCADE"), index=True)
    seq_index: Mapped[int] = mapped_column(Integer, nullable=False)
    timestamp_sec: Mapped[float] = mapped_column(Float, index=True, nullable=False)
    timestamp_utc: Mapped[str | None] = mapped_column(String(64), nullable=True)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    altitude_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    altitude_ref: Mapped[str] = mapped_column(String(16), default="agl", nullable=False)
    ground_elev_m: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    yaw_deg: Mapped[float | None] = mapped_column(Float, nullable=True)
    pitch_deg: Mapped[float | None] = mapped_column(Float, nullable=True)
    roll_deg: Mapped[float | None] = mapped_column(Float, nullable=True)
    gimbal_yaw_deg: Mapped[float | None] = mapped_column(Float, nullable=True)
    gimbal_pitch_deg: Mapped[float | None] = mapped_column(Float, nullable=True)
    gimbal_roll_deg: Mapped[float | None] = mapped_column(Float, nullable=True)
    gimbal_mode: Mapped[str] = mapped_column(String(24), default="absolute_ned", nullable=False)
    source_format: Mapped[str] = mapped_column(String(16), nullable=False)

    file: Mapped[UploadedFile] = relationship(back_populates="telemetry_points")


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    mission_id: Mapped[str] = mapped_column(String(36), ForeignKey("missions.id", ondelete="CASCADE"), index=True)
    video_file_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("uploaded_files.id", ondelete="SET NULL"), nullable=True
    )
    telemetry_file_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("uploaded_files.id", ondelete="SET NULL"), nullable=True
    )
    calibration_file_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("uploaded_files.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(32), default="queued", nullable=False)
    stage: Mapped[str] = mapped_column(String(48), default="queued", nullable=False)
    total_frames: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sampled_frames: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    skipped_duplicates: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    frames_processed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    detections_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    unique_tracks_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    georeferenced_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    approximate_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    ungeoreferenced_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    vision_backend: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    inference_device: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    avg_inference_ms: Mapped[float | None] = mapped_column(Float, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    logs_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    mission: Mapped[Mission] = relationship(back_populates="jobs")


class Detection(Base):
    __tablename__ = "detections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mission_id: Mapped[str] = mapped_column(String(36), ForeignKey("missions.id", ondelete="CASCADE"), index=True)
    job_id: Mapped[str] = mapped_column(String(36), ForeignKey("processing_jobs.id", ondelete="CASCADE"), index=True)
    file_id: Mapped[str] = mapped_column(String(36), ForeignKey("uploaded_files.id", ondelete="CASCADE"), index=True)
    track_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    object_class: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    raw_model_class: Mapped[str] = mapped_column(String(64), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    bbox_x1: Mapped[float] = mapped_column(Float, nullable=False)
    bbox_y1: Mapped[float] = mapped_column(Float, nullable=False)
    bbox_x2: Mapped[float] = mapped_column(Float, nullable=False)
    bbox_y2: Mapped[float] = mapped_column(Float, nullable=False)
    pixel_anchor_x: Mapped[float] = mapped_column(Float, nullable=False)
    pixel_anchor_y: Mapped[float] = mapped_column(Float, nullable=False)
    frame_index: Mapped[int] = mapped_column(Integer, nullable=False)
    timestamp_sec: Mapped[float] = mapped_column(Float, nullable=False)
    timestamp_utc: Mapped[str | None] = mapped_column(String(64), nullable=True)
    image_width: Mapped[int] = mapped_column(Integer, nullable=False)
    image_height: Mapped[int] = mapped_column(Integer, nullable=False)
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    altitude_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    slant_range_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    georeferencing_status: Mapped[str] = mapped_column(String(24), nullable=False)
    georeferencing_note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    missing_metadata_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    drone_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    drone_lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    drone_alt_m: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    data_origin: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    mission: Mapped[Mission] = relationship(back_populates="detections")


class GeorefValidationRun(Base):
    __tablename__ = "georef_validation_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    mission_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("missions.id", ondelete="SET NULL"), nullable=True
    )
    run_type: Mapped[str] = mapped_column(String(24), nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    mean_error_m: Mapped[float] = mapped_column(Float, nullable=False)
    median_error_m: Mapped[float] = mapped_column(Float, nullable=False)
    p95_error_m: Mapped[float] = mapped_column(Float, nullable=False)
    max_error_m: Mapped[float] = mapped_column(Float, nullable=False)
    meets_10m_target: Mapped[bool] = mapped_column(Boolean, nullable=False)
    target_scope_note: Mapped[str] = mapped_column(String(255), nullable=False)
    noise_config_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    dominant_error_sources_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    details_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
