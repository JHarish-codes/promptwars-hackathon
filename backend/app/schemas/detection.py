"""Detection and summary schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class DetectionResponse(BaseModel):
    id: int
    mission_id: str
    job_id: str
    file_id: str
    track_id: int | None
    object_class: str
    raw_model_class: str
    confidence: float
    bbox_x1: float
    bbox_y1: float
    bbox_x2: float
    bbox_y2: float
    pixel_anchor_x: float
    pixel_anchor_y: float
    frame_index: int
    timestamp_sec: float
    timestamp_utc: str | None
    image_width: int
    image_height: int
    latitude: float | None
    longitude: float | None
    altitude_m: float | None
    slant_range_m: float | None
    georeferencing_status: str
    georeferencing_note: str | None
    missing_metadata_json: list[str]
    drone_lat: float | None
    drone_lon: float | None
    drone_alt_m: float | None
    source: str
    data_origin: str
    created_at: datetime

    model_config = {"from_attributes": True}


class DetectionSummaryResponse(BaseModel):
    mission_id: str
    is_demo: bool
    total_detections: int
    unique_tracks: int
    unique_people_tracks: int
    by_class: dict[str, int]
    unique_tracks_by_class: dict[str, int]
    georef_status_counts: dict[str, int]
    average_confidence: float | None
