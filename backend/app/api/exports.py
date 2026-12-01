"""GeoJSON, CSV, and annotated media export endpoints."""

from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import Settings, get_settings
from app.core.security import AuthenticatedUser
from app.db.database import get_db
from app.db.models import Detection, Mission, UploadedFile
from app.services.export import build_detections_csv, build_detections_geojson
from app.services.storage import resolve_storage_path

router = APIRouter(tags=["exports"])


@router.get("/api/v1/missions/{mission_id}/export/geojson")
def export_geojson(
    mission_id: str,
    include_approximate: bool = Query(default=True),
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(get_current_user),
) -> Response:
    mission = db.get(Mission, mission_id)
    if mission is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")

    detections = list(
        db.scalars(
            select(Detection)
            .where(Detection.mission_id == mission_id)
            .order_by(Detection.timestamp_sec.asc(), Detection.id.asc())
        ).all()
    )
    fc = build_detections_geojson(mission, detections, include_approximate=include_approximate)
    body = json.dumps(fc, indent=2)
    filename = f"meetpu_{mission.id[:8]}_detections.geojson"
    return Response(
        content=body,
        media_type="application/geo+json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/api/v1/missions/{mission_id}/export/csv")
def export_csv(
    mission_id: str,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(get_current_user),
) -> Response:
    mission = db.get(Mission, mission_id)
    if mission is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")

    detections = list(
        db.scalars(
            select(Detection)
            .where(Detection.mission_id == mission_id)
            .order_by(Detection.timestamp_sec.asc(), Detection.id.asc())
        ).all()
    )
    csv_text = build_detections_csv(mission, detections)
    filename = f"meetpu_{mission.id[:8]}_detections.csv"
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/api/v1/uploads/{file_id}/download")
def download_upload_artifact(
    file_id: str,
    kind: Literal["annotated", "original"] = Query(default="annotated"),
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    row = db.get(UploadedFile, file_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found.")
    rel = row.annotated_path if kind == "annotated" else row.stored_path
    if not rel:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Requested media artifact does not exist.",
        )
    file_path = resolve_storage_path(rel, settings)
    if not file_path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Artifact missing on disk.")

    dl_name = f"annotated_{row.original_filename}" if kind == "annotated" else row.original_filename
    if kind == "annotated" and file_path.suffix != "":
        dl_name = f"{file_path.stem}{file_path.suffix}"
    return FileResponse(path=file_path, filename=dl_name)
