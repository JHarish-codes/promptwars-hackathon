"""Validated upload endpoints, telemetry retrieval, and authenticated Range video streaming."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse, Response, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_operator
from app.core.config import Settings, get_settings
from app.core.security import (
    AuthenticatedUser,
    AuthError,
    create_stream_token,
    decode_and_verify_token,
)
from app.db.database import get_db
from app.db.models import Mission, TelemetryPoint, UploadedFile
from app.schemas.upload import (
    StreamTokenResponse,
    TelemetryPointResponse,
    UploadedFileResponse,
)
from app.services.storage import (
    UploadValidationError,
    resolve_storage_path,
    save_and_validate_upload,
)

router = APIRouter(tags=["uploads"])


def _to_file_response(row: UploadedFile) -> UploadedFileResponse:
    return UploadedFileResponse(
        id=row.id,
        mission_id=row.mission_id,
        file_kind=row.file_kind,
        original_filename=row.original_filename,
        mime_type=row.mime_type,
        size_bytes=row.size_bytes,
        sha256=row.sha256,
        has_annotated=bool(row.annotated_path),
        metadata_json=row.metadata_json,
        data_origin=row.data_origin,
        created_at=row.created_at,
    )


@router.post(
    "/api/v1/missions/{mission_id}/uploads/{kind}",
    response_model=UploadedFileResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_mission_file(
    mission_id: str,
    kind: Literal["video", "image", "telemetry", "camera_calibration"],
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(require_operator),
    settings: Settings = Depends(get_settings),
) -> UploadedFileResponse:
    mission = db.get(Mission, mission_id)
    if mission is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")

    try:
        stored = await save_and_validate_upload(
            upload=file,
            mission_id=mission_id,
            expected_kind=kind,
            settings=settings,
        )
    except UploadValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    row = UploadedFile(
        id=stored.file_id,
        mission_id=mission_id,
        file_kind=stored.file_kind,
        original_filename=stored.original_filename,
        stored_path=stored.stored_rel_path,
        mime_type=stored.mime_type,
        size_bytes=stored.size_bytes,
        sha256=stored.sha256,
        metadata_json=stored.metadata_json,
        data_origin="demo_mode" if mission.is_demo else "real_upload",
    )
    db.add(row)
    db.flush()

    if stored.telemetry_result is not None:
        pts = stored.telemetry_result.points
        db.add_all(
            [
                TelemetryPoint(
                    mission_id=mission_id,
                    file_id=row.id,
                    seq_index=pt.seq_index,
                    timestamp_sec=pt.timestamp_sec,
                    timestamp_utc=pt.timestamp_utc,
                    latitude=pt.latitude,
                    longitude=pt.longitude,
                    altitude_m=pt.altitude_m,
                    altitude_ref=pt.altitude_ref,
                    ground_elev_m=pt.ground_elev_m,
                    yaw_deg=pt.yaw_deg,
                    pitch_deg=pt.pitch_deg,
                    roll_deg=pt.roll_deg,
                    gimbal_yaw_deg=pt.gimbal_yaw_deg,
                    gimbal_pitch_deg=pt.gimbal_pitch_deg,
                    gimbal_roll_deg=pt.gimbal_roll_deg,
                    gimbal_mode=pt.gimbal_mode,
                    source_format=pt.source_format,
                )
                for pt in pts
            ]
        )
        # Set mission center coordinates automatically if currently unset
        if mission.center_lat is None or mission.center_lon is None:
            valid_gps = [p for p in pts if p.latitude is not None and p.longitude is not None]
            if valid_gps:
                mission.center_lat = valid_gps[0].latitude
                mission.center_lon = valid_gps[0].longitude

    db.commit()
    db.refresh(row)
    return _to_file_response(row)


@router.get(
    "/api/v1/missions/{mission_id}/files",
    response_model=list[UploadedFileResponse],
)
def list_mission_files(
    mission_id: str,
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(get_current_user),
) -> list[UploadedFileResponse]:
    mission = db.get(Mission, mission_id)
    if mission is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")
    rows = db.scalars(
        select(UploadedFile).where(UploadedFile.mission_id == mission_id).order_by(UploadedFile.created_at.desc())
    ).all()
    return [_to_file_response(r) for r in rows]


@router.get(
    "/api/v1/missions/{mission_id}/telemetry",
    response_model=list[TelemetryPointResponse],
)
def get_mission_telemetry(
    mission_id: str,
    file_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _user: AuthenticatedUser = Depends(get_current_user),
) -> list[TelemetryPointResponse]:
    mission = db.get(Mission, mission_id)
    if mission is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mission not found.")

    target_file_id = file_id
    if target_file_id is None:
        latest_tel = db.scalar(
            select(UploadedFile)
            .where(
                UploadedFile.mission_id == mission_id,
                UploadedFile.file_kind.in_(["telemetry_csv", "telemetry_srt"]),
            )
            .order_by(UploadedFile.created_at.desc())
        )
        if latest_tel is None:
            return []
        target_file_id = latest_tel.id

    pts = db.scalars(
        select(TelemetryPoint)
        .where(TelemetryPoint.file_id == target_file_id)
        .order_by(TelemetryPoint.timestamp_sec.asc())
    ).all()
    return [TelemetryPointResponse.model_validate(p) for p in pts]


@router.get(
    "/api/v1/uploads/{file_id}/stream-token",
    response_model=StreamTokenResponse,
)
def issue_stream_token(
    file_id: str,
    kind: Literal["original", "annotated"] = Query(default="annotated"),
    db: Session = Depends(get_db),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> StreamTokenResponse:
    row = db.get(UploadedFile, file_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found.")
    if kind == "annotated" and not row.annotated_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Annotated output is not generated yet for this file.",
        )
    ttl = 600
    token = create_stream_token(user, file_id=file_id, kind=kind, settings=settings, ttl_seconds=ttl)
    return StreamTokenResponse(
        stream_token=token,
        stream_url=f"/api/v1/uploads/{file_id}/media?kind={kind}&stream_token={token}",
        expires_in_seconds=ttl,
    )


@router.get("/api/v1/uploads/{file_id}/media")
def stream_media_file(
    file_id: str,
    request: Request,
    kind: Literal["original", "annotated"] = Query(default="annotated"),
    stream_token: str | None = Query(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    """Serve original or annotated video/image securely via signed stream_token or Bearer token."""
    auth_header = request.headers.get("authorization", "")
    authorized = False
    if stream_token:
        try:
            claims = decode_and_verify_token(stream_token, settings=settings, expected_type="stream")
            if claims.get("file_id") == file_id and claims.get("kind") == kind:
                authorized = True
        except AuthError:
            authorized = False
    elif auth_header.lower().startswith("bearer "):
        try:
            decode_and_verify_token(auth_header[7:].strip(), settings=settings, expected_type="access")
            authorized = True
        except AuthError:
            authorized = False

    if not authorized:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Valid stream or access token required.")

    row = db.get(UploadedFile, file_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found.")

    rel = row.annotated_path if kind == "annotated" else row.stored_path
    if not rel:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Requested media variant not available.")

    file_path = resolve_storage_path(rel, settings)
    if not file_path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media file missing on storage.")

    if kind == "annotated":
        media_type = (row.metadata_json or {}).get("annotated_mime_type") or (
            "image/png" if file_path.suffix == ".png" else "video/webm" if file_path.suffix == ".webm" else "video/mp4"
        )
    else:
        media_type = (
            row.mime_type
            if row.mime_type != "application/octet-stream"
            else ("video/mp4" if file_path.suffix == ".mp4" else "image/jpeg")
        )

    file_size = file_path.stat().st_size
    range_header = request.headers.get("range")
    if not range_header:
        return FileResponse(path=file_path, media_type=media_type)

    # Parse HTTP Range: bytes=start-end for smooth <video> seeking
    try:
        unit, range_spec = range_header.strip().split("=", 1)
        if unit != "bytes":
            raise ValueError("Only byte ranges supported")
        start_str, end_str = range_spec.split("-", 1)
        start = int(start_str) if start_str else 0
        end = int(end_str) if end_str else file_size - 1
        end = min(end, file_size - 1)
        if start < 0 or start > end or start >= file_size:
            raise ValueError("Invalid byte range")
    except ValueError:
        return Response(status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE)

    length = end - start + 1

    def _iter_file(chunk_size: int = 256 * 1024):
        with file_path.open("rb") as fp:
            fp.seek(start)
            remaining = length
            while remaining > 0:
                chunk = fp.read(min(chunk_size, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
                yield chunk

    headers = {
        "Content-Range": f"bytes {start}-{end}/{file_size}",
        "Accept-Ranges": "bytes",
        "Content-Length": str(length),
    }
    return StreamingResponse(
        _iter_file(), status_code=status.HTTP_206_PARTIAL_CONTENT, media_type=media_type, headers=headers
    )
