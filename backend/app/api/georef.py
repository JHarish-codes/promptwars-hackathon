"""Georeferencing synthetic validation harness and GCP evaluation endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_operator
from app.core.security import AuthenticatedUser
from app.db.database import get_db
from app.db.models import GeorefValidationRun, Mission
from app.schemas.georef import (
    GCPValidationRequest,
    GeorefValidationResponse,
    SyntheticValidationRequest,
)
from app.services.georeferencing import (
    CameraCalibration,
    evaluate_gcps,
    run_synthetic_validation,
)

router = APIRouter(prefix="/api/v1/georef", tags=["georeferencing"])


@router.post("/validate/synthetic", response_model=GeorefValidationResponse)
def validate_synthetic_georeferencing(
    payload: SyntheticValidationRequest,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(require_operator),
) -> GeorefValidationResponse:
    if payload.mission_id and db.get(Mission, payload.mission_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")

    result = run_synthetic_validation(
        sample_count=payload.sample_count,
        seed=payload.seed,
        altitude_agl_m=payload.altitude_agl_m,
        gimbal_pitch_deg=payload.gimbal_pitch_deg,
        gnss_sigma_m=payload.gnss_sigma_m,
        altitude_sigma_m=payload.altitude_sigma_m,
        yaw_sigma_deg=payload.yaw_sigma_deg,
        pitch_sigma_deg=payload.pitch_sigma_deg,
        roll_sigma_deg=payload.roll_sigma_deg,
        pixel_sigma_px=payload.pixel_sigma_px,
    )
    run = GeorefValidationRun(
        mission_id=payload.mission_id,
        **result,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return GeorefValidationResponse.model_validate(run)


@router.post("/validate/gcp", response_model=GeorefValidationResponse)
def validate_gcp_georeferencing(
    payload: GCPValidationRequest,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(require_operator),
) -> GeorefValidationResponse:
    if payload.mission_id and db.get(Mission, payload.mission_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")

    calib = CameraCalibration(
        fx=payload.fx,
        fy=payload.fy,
        cx=payload.cx,
        cy=payload.cy,
        image_width=payload.image_width,
        image_height=payload.image_height,
        k1=payload.k1,
        k2=payload.k2,
        p1=payload.p1,
        p2=payload.p2,
        k3=payload.k3,
    )
    try:
        result = evaluate_gcps(
            observations=[obs.model_dump() for obs in payload.observations],
            calib=calib,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    run = GeorefValidationRun(
        mission_id=payload.mission_id,
        **result,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return GeorefValidationResponse.model_validate(run)


@router.get("/validations", response_model=list[GeorefValidationResponse])
def list_validations(
    mission_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(get_current_user),
) -> list[GeorefValidationResponse]:
    stmt = select(GeorefValidationRun)
    if mission_id:
        stmt = stmt.where((GeorefValidationRun.mission_id == mission_id) | (GeorefValidationRun.mission_id.is_(None)))
    stmt = stmt.order_by(GeorefValidationRun.created_at.desc()).limit(25)
    rows = db.scalars(stmt).all()
    return [GeorefValidationResponse.model_validate(r) for r in rows]
