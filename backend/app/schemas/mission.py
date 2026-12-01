"""Mission schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

DisasterType = Literal["flood", "cyclone", "earthquake", "landslide", "other"]


class MissionCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    disaster_type: DisasterType = "flood"
    location_name: str = Field(min_length=2, max_length=200)
    center_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    center_lon: float | None = Field(default=None, ge=-180.0, le=180.0)
    description: str = Field(default="", max_length=2000)


class MissionResponse(BaseModel):
    id: str
    name: str
    disaster_type: str
    location_name: str
    center_lat: float | None
    center_lon: float | None
    description: str
    is_demo: bool
    status: str
    created_by: str
    created_at: datetime
    updated_at: datetime
    files_count: int = 0
    detections_count: int = 0
    unique_tracks_count: int = 0
    georeferenced_count: int = 0

    model_config = {"from_attributes": True}
