"""Mission CRUD and Demo Mission endpoints."""

from __future__ import annotations

import shutil

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_operator
from app.core.config import Settings, get_settings
from app.core.security import AuthenticatedUser
from app.db.database import get_db
from app.db.models import Detection, Mission, UploadedFile
from app.schemas.job import ProcessingJobResponse
from app.schemas.mission import MissionCreate, MissionResponse
from app.services.demo import create_demo_mission_and_start

router = APIRouter(prefix="/api/v1/missions", tags=["missions"])


def _mission_to_response(db: Session, mission: Mission) -> MissionResponse:
    files_count = db.scalar(select(func.count(UploadedFile.id)).where(UploadedFile.mission_id == mission.id)) or 0
    detections_count = db.scalar(select(func.count(Detection.id)).where(Detection.mission_id == mission.id)) or 0
    unique_tracks_count = (
        db.scalar(
            select(func.count(distinct(Detection.track_id))).where(
                Detection.mission_id == mission.id,
                Detection.track_id.is_not(None),
            )
        )
        or 0
    )
    georef_count = (
        db.scalar(
            select(func.count(Detection.id)).where(
                Detection.mission_id == mission.id,
                Detection.georeferencing_status.in_(["georeferenced", "approximate"]),
            )
        )
        or 0
    )

    return MissionResponse(
        id=mission.id,
        name=mission.name,
        disaster_type=mission.disaster_type,
        location_name=mission.location_name,
        center_lat=mission.center_lat,
        center_lon=mission.center_lon,
        description=mission.description,
        is_demo=mission.is_demo,
        status=mission.status,
        created_by=mission.created_by,
        created_at=mission.created_at,
        updated_at=mission.updated_at,
        files_count=int(files_count),
        detections_count=int(detections_count),
        unique_tracks_count=int(unique_tracks_count),
        georeferenced_count=int(georef_count),
    )


@router.get("", response_model=list[MissionResponse])
def list_missions(
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(get_current_user),
) -> list[MissionResponse]:
    missions = db.scalars(select(Mission).order_by(Mission.created_at.desc())).all()
    return [_mission_to_response(db, m) for m in missions]


@router.post("", response_model=MissionResponse, status_code=status.HTTP_201_CREATED)
def create_mission(
    payload: MissionCreate,
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_operator),
) -> MissionResponse:
    mission = Mission(
        name=payload.name.strip(),
        disaster_type=payload.disaster_type,
        location_name=payload.location_name.strip(),
        center_lat=payload.center_lat,
        center_lon=payload.center_lon,
        description=payload.description.strip(),
        is_demo=False,
        status="created",
        created_by=user.username,
    )
    db.add(mission)
    db.commit()
    db.refresh(mission)
    return _mission_to_response(db, mission)


@router.post("/demo", status_code=status.HTTP_201_CREATED)
def launch_demo_mission(
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(require_operator),
    settings: Settings = Depends(get_settings),
) -> dict:
    try:
        mission, job = create_demo_mission_and_start(
            db=db,
            username=user.username,
            settings=settings,
            run_async=True,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return {
        "mission": _mission_to_response(db, mission),
        "job": ProcessingJobResponse.model_validate(job),
    }


@router.get("/{mission_id}", response_model=MissionResponse)
def get_mission(
    mission_id: str,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(get_current_user),
) -> MissionResponse:
    mission = db.get(Mission, mission_id)
    if mission is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")
    return _mission_to_response(db, mission)


@router.delete("/{mission_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_mission(
    mission_id: str,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(require_operator),
    settings: Settings = Depends(get_settings),
) -> None:
    mission = db.get(Mission, mission_id)
    if mission is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")
    mission_dir = (settings.storage_dir / mission_id).resolve()
    base = settings.storage_dir.resolve()
    db.delete(mission)
    db.commit()
    if base in mission_dir.parents and mission_dir.exists():
        shutil.rmtree(mission_dir, ignore_errors=True)
