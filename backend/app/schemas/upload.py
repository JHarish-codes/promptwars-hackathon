"""Upload and telemetry metadata schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class UploadedFileResponse(BaseModel):
    id: str
    mission_id: str
    file_kind: str
    original_filename: str
    mime_type: str
    size_bytes: int
    sha256: str
    has_annotated: bool = False
    metadata_json: dict[str, Any]
    data_origin: str
    created_at: datetime

    model_config = {"from_attributes": True}


class StreamTokenResponse(BaseModel):
    stream_token: str
    stream_url: str
    expires_in_seconds: int


class TelemetryPointResponse(BaseModel):
    seq_index: int
    timestamp_sec: float
    timestamp_utc: str | None
    latitude: float | None
    longitude: float | None
    altitude_m: float | None
    altitude_ref: str
    ground_elev_m: float
    yaw_deg: float | None
    pitch_deg: float | None
    roll_deg: float | None
    gimbal_yaw_deg: float | None
    gimbal_pitch_deg: float | None
    gimbal_roll_deg: float | None
    gimbal_mode: str
    source_format: str

    model_config = {"from_attributes": True}


class CameraCalibrationSchema(BaseModel):
    fx: float = Field(gt=0.0, description="Focal length X in pixels")
    fy: float = Field(gt=0.0, description="Focal length Y in pixels")
    cx: float = Field(ge=0.0, description="Principal point X in pixels")
    cy: float = Field(ge=0.0, description="Principal point Y in pixels")
    image_width: int = Field(gt=0, le=20000)
    image_height: int = Field(gt=0, le=20000)
    k1: float = 0.0
    k2: float = 0.0
    p1: float = 0.0
    p2: float = 0.0
    k3: float = 0.0
    gimbal_mode: str = Field(default="absolute_ned", pattern="^(absolute_ned|body_relative)$")
    mounting_pitch_deg: float = Field(default=-90.0, ge=-180.0, le=180.0)
    mounting_yaw_deg: float = Field(default=0.0, ge=-180.0, le=180.0)
    mounting_roll_deg: float = Field(default=0.0, ge=-180.0, le=180.0)
