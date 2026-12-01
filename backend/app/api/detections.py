"""Detections query and summary endpoints."""

from __future__ import annotations

from collections import Counter

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.security import AuthenticatedUser
from app.db.database import get_db
from app.db.models import Detection, Mission
from app.schemas.detection import DetectionResponse, DetectionSummaryResponse

router = APIRouter(tags=["detections"])


@router.get(
    "/api/v1/missions/{mission_id}/detections",
    response_model=list[DetectionResponse],
)
def list_mission_detections(
    mission_id: str,
    object_class: str | None = Query(default=None),
    georef_status: str | None = Query(default=None),
    min_confidence: float | None = Query(default=None, ge=0.0, le=1.0),
    track_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(get_current_user),
) -> list[DetectionResponse]:
    mission = db.get(Mission, mission_id)
    if mission is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")

    stmt = select(Detection).where(Detection.mission_id == mission_id)
    if object_class:
        stmt = stmt.where(Detection.object_class == object_class)
    if georef_status:
        stmt = stmt.where(Detection.georeferencing_status == georef_status)
    if min_confidence is not None:
        stmt = stmt.where(Detection.confidence >= min_confidence)
    if track_id is not None:
        stmt = stmt.where(Detection.track_id == track_id)

    stmt = stmt.order_by(Detection.timestamp_sec.asc(), Detection.id.asc())
    rows = db.scalars(stmt).all()
    return [DetectionResponse.model_validate(r) for r in rows]


@router.get(
    "/api/v1/missions/{mission_id}/detections/summary",
    response_model=DetectionSummaryResponse,
)
def get_detection_summary(
    mission_id: str,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(get_current_user),
) -> DetectionSummaryResponse:
    mission = db.get(Mission, mission_id)
    if mission is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")

    rows = db.scalars(select(Detection).where(Detection.mission_id == mission_id)).all()
    by_class: Counter[str] = Counter()
    georef_counts: Counter[str] = Counter()
    tracks_by_class: dict[str, set[int]] = {}
    all_tracks: set[int] = set()
    confs: list[float] = []

    for r in rows:
        by_class[r.object_class] += 1
        georef_counts[r.georeferencing_status] += 1
        confs.append(float(r.confidence))
        if r.track_id is not None:
            all_tracks.add(r.track_id)
            tracks_by_class.setdefault(r.object_class, set()).add(r.track_id)

    unique_tracks_by_class = {cls: len(tids) for cls, tids in tracks_by_class.items()}
    return DetectionSummaryResponse(
        mission_id=mission_id,
        is_demo=mission.is_demo,
        total_detections=len(rows),
        unique_tracks=len(all_tracks),
        unique_people_tracks=unique_tracks_by_class.get("person", 0),
        by_class=dict(by_class),
        unique_tracks_by_class=unique_tracks_by_class,
        georef_status_counts=dict(georef_counts),
        average_confidence=round(sum(confs) / len(confs), 4) if confs else None,
    )
