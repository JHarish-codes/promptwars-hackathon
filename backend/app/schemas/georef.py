"""Georeferencing validation and GCP evaluation schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class SyntheticValidationRequest(BaseModel):
    mission_id: str | None = None
    sample_count: int = Field(default=200, ge=20, le=2000)
    seed: int = Field(default=42, ge=0)
    altitude_agl_m: float = Field(default=85.0, ge=15.0, le=500.0)
    gimbal_pitch_deg: float = Field(default=-55.0, ge=-90.0, le=-15.0)
    gnss_sigma_m: float = Field(default=1.8, ge=0.0, le=25.0)
    altitude_sigma_m: float = Field(default=1.2, ge=0.0, le=20.0)
    yaw_sigma_deg: float = Field(default=1.5, ge=0.0, le=15.0)
    pitch_sigma_deg: float = Field(default=0.7, ge=0.0, le=10.0)
    roll_sigma_deg: float = Field(default=0.6, ge=0.0, le=10.0)
    pixel_sigma_px: float = Field(default=2.5, ge=0.0, le=25.0)


class GCPObservation(BaseModel):
    label: str = Field(min_length=1, max_length=64)
    pixel_x: float
    pixel_y: float
    true_lat: float = Field(ge=-90.0, le=90.0)
    true_lon: float = Field(ge=-180.0, le=180.0)
    true_elev_m: float = 0.0
    drone_lat: float = Field(ge=-90.0, le=90.0)
    drone_lon: float = Field(ge=-180.0, le=180.0)
    drone_alt_agl_m: float = Field(gt=0.0, le=5000.0)
    yaw_deg: float
    pitch_deg: float
    roll_deg: float = 0.0
    gimbal_mode: str = "absolute_ned"


class GCPValidationRequest(BaseModel):
    mission_id: str | None = None
    image_width: int = Field(default=1280, gt=0)
    image_height: int = Field(default=720, gt=0)
    fx: float = Field(default=1100.0, gt=0.0)
    fy: float = Field(default=1100.0, gt=0.0)
    cx: float = Field(default=640.0, ge=0.0)
    cy: float = Field(default=360.0, ge=0.0)
    k1: float = 0.0
    k2: float = 0.0
    p1: float = 0.0
    p2: float = 0.0
    k3: float = 0.0
    observations: list[GCPObservation] = Field(min_length=1, max_length=500)


class GeorefValidationResponse(BaseModel):
    id: str
    mission_id: str | None
    run_type: str
    sample_count: int
    mean_error_m: float
    median_error_m: float
    p95_error_m: float
    max_error_m: float
    meets_10m_target: bool
    target_scope_note: str
    noise_config_json: dict[str, Any]
    dominant_error_sources_json: list[dict[str, Any]]
    details_json: dict[str, Any]
    created_at: datetime

    model_config = {"from_attributes": True}
