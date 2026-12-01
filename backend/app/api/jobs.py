"""Processing job trigger and status endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_operator
from app.core.config import Settings, get_settings
from app.core.security import AuthenticatedUser
from app.db.database import get_db
from app.db.models import Mission, ProcessingJob, UploadedFile
from app.schemas.job import JobStartRequest, ProcessingJobResponse
from app.services.pipeline import submit_processing_job

router = APIRouter(tags=["jobs"])


@router.post(
    "/api/v1/missions/{mission_id}/jobs",
    response_model=ProcessingJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def start_processing_job(
    mission_id: str,
    payload: JobStartRequest,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(require_operator),
    settings: Settings = Depends(get_settings),
) -> ProcessingJobResponse:
    mission = db.get(Mission, mission_id)
    if mission is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")

    # Resolve video/image file
    if payload.video_file_id:
        media = db.get(UploadedFile, payload.video_file_id)
        if media is None or media.mission_id != mission_id or media.file_kind not in {"video", "image"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Specified video/image file does not belong to this mission.",
            )
    else:
        media = db.scalar(
            select(UploadedFile)
            .where(
                UploadedFile.mission_id == mission_id,
                UploadedFile.file_kind.in_(["video", "image"]),
            )
            .order_by(UploadedFile.created_at.desc())
        )
        if media is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Upload a UAV video or image before starting analysis.",
            )

    # Resolve optional telemetry file
    tel_file = None
    if payload.telemetry_file_id:
        tel_file = db.get(UploadedFile, payload.telemetry_file_id)
        if (
            tel_file is None
            or tel_file.mission_id != mission_id
            or tel_file.file_kind not in {"telemetry_csv", "telemetry_srt"}
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Specified telemetry file does not belong to this mission.",
            )
    else:
        tel_file = db.scalar(
            select(UploadedFile)
            .where(
                UploadedFile.mission_id == mission_id,
                UploadedFile.file_kind.in_(["telemetry_csv", "telemetry_srt"]),
            )
            .order_by(UploadedFile.created_at.desc())
        )

    # Resolve optional calibration file
    calib_file = None
    if payload.calibration_file_id:
        calib_file = db.get(UploadedFile, payload.calibration_file_id)
        if calib_file is None or calib_file.mission_id != mission_id or calib_file.file_kind != "camera_calibration":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Specified calibration file does not belong to this mission.",
            )
    else:
        calib_file = db.scalar(
            select(UploadedFile)
            .where(
                UploadedFile.mission_id == mission_id,
                UploadedFile.file_kind == "camera_calibration",
            )
            .order_by(UploadedFile.created_at.desc())
        )

    job = ProcessingJob(
        mission_id=mission_id,
        video_file_id=media.id,
        telemetry_file_id=tel_file.id if tel_file else None,
        calibration_file_id=calib_file.id if calib_file else None,
        status="queued",
        stage="queued",
        logs_json=[],
    )
    db.add(job)
    mission.status = "processing"
    db.commit()
    db.refresh(job)

    submit_processing_job(job.id, settings=settings, bind_engine=db.get_bind())
    return ProcessingJobResponse.model_validate(job)


@router.get(
    "/api/v1/missions/{mission_id}/jobs",
    response_model=list[ProcessingJobResponse],
)
def list_mission_jobs(
    mission_id: str,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(get_current_user),
) -> list[ProcessingJobResponse]:
    mission = db.get(Mission, mission_id)
    if mission is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")
    jobs = db.scalars(
        select(ProcessingJob).where(ProcessingJob.mission_id == mission_id).order_by(ProcessingJob.created_at.desc())
    ).all()
    return [ProcessingJobResponse.model_validate(j) for j in jobs]


@router.get("/api/v1/jobs/{job_id}", response_model=ProcessingJobResponse)
def get_job_status(
    job_id: str,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(get_current_user),
) -> ProcessingJobResponse:
    job = db.get(ProcessingJob, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
    return ProcessingJobResponse.model_validate(job)
