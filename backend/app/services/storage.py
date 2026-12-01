"""Validated file upload handling and safe storage."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
from fastapi import UploadFile
from PIL import Image, UnidentifiedImageError

from app.core.config import Settings
from app.schemas.upload import CameraCalibrationSchema
from app.services.telemetry import (
    TelemetryParseResult,
    TelemetryValidationError,
    parse_csv_telemetry,
    parse_srt_telemetry,
)


class UploadValidationError(ValueError):
    """Raised when an uploaded file fails type, size, or integrity validation."""

    def __init__(self, message: str, status_code: int = 422) -> None:
        super().__init__(message)
        self.status_code = status_code


VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}
TELEMETRY_EXTENSIONS = {".csv", ".srt"}
CALIBRATION_EXTENSIONS = {".json"}

_SAFE_NAME_RE = re.compile(r"[^a-zA-Z0-9._-]+")


def sanitize_display_filename(filename: str | None) -> str:
    base = Path(filename or "upload.bin").name
    cleaned = _SAFE_NAME_RE.sub("_", base).strip("._")
    return cleaned[:200] or "upload.bin"


@dataclass
class StoredUploadResult:
    file_id: str
    file_kind: str
    original_filename: str
    stored_rel_path: str
    mime_type: str
    size_bytes: int
    sha256: str
    metadata_json: dict[str, Any]
    telemetry_result: TelemetryParseResult | None = None


async def save_and_validate_upload(
    upload: UploadFile,
    mission_id: str,
    expected_kind: str,
    settings: Settings,
) -> StoredUploadResult:
    """Stream upload to disk safely, validate contents, and reject invalid data."""
    display_name = sanitize_display_filename(upload.filename)
    ext = Path(display_name).suffix.lower()

    if expected_kind == "video" and ext not in VIDEO_EXTENSIONS:
        raise UploadValidationError(f"Unsupported video extension '{ext}'. Allowed: {sorted(VIDEO_EXTENSIONS)}.")
    if expected_kind == "image" and ext not in IMAGE_EXTENSIONS:
        raise UploadValidationError(f"Unsupported image extension '{ext}'. Allowed: {sorted(IMAGE_EXTENSIONS)}.")
    if expected_kind == "telemetry" and ext not in TELEMETRY_EXTENSIONS:
        raise UploadValidationError(
            f"Unsupported telemetry extension '{ext}'. Allowed: {sorted(TELEMETRY_EXTENSIONS)}."
        )
    if expected_kind == "camera_calibration" and ext not in CALIBRATION_EXTENSIONS:
        raise UploadValidationError("Camera calibration must be a .json file.")

    file_id = str(uuid.uuid4())
    mission_dir = settings.storage_dir / mission_id
    mission_dir.mkdir(parents=True, exist_ok=True)
    temp_path = mission_dir / f".tmp_{file_id}{ext}"
    final_path = mission_dir / f"{file_id}{ext}"

    hasher = hashlib.sha256()
    size_bytes = 0
    chunk_size = 1024 * 1024

    try:
        with temp_path.open("wb") as out_fp:
            while True:
                chunk = await upload.read(chunk_size)
                if not chunk:
                    break
                size_bytes += len(chunk)
                if size_bytes > settings.max_upload_bytes:
                    raise UploadValidationError(
                        f"File exceeds maximum allowed size of {settings.max_upload_mb} MB.",
                        status_code=413,
                    )
                hasher.update(chunk)
                out_fp.write(chunk)

        if size_bytes == 0:
            raise UploadValidationError("Uploaded file is empty (0 bytes).")

        sha256_hex = hasher.hexdigest()
        metadata: dict[str, Any] = {}
        telemetry_result: TelemetryParseResult | None = None
        resolved_kind = expected_kind

        if expected_kind == "video":
            metadata = validate_video_file(temp_path)
        elif expected_kind == "image":
            metadata = validate_image_file(temp_path)
        elif expected_kind == "telemetry":
            raw_bytes = temp_path.read_bytes()
            try:
                if ext == ".csv":
                    telemetry_result = parse_csv_telemetry(raw_bytes)
                    resolved_kind = "telemetry_csv"
                else:
                    telemetry_result = parse_srt_telemetry(raw_bytes)
                    resolved_kind = "telemetry_srt"
            except TelemetryValidationError as exc:
                raise UploadValidationError(str(exc), status_code=422) from exc
            metadata = {
                "source_format": telemetry_result.source_format,
                "point_count": len(telemetry_result.points),
                "duration_sec": round(telemetry_result.duration_sec, 3),
                "has_gps": telemetry_result.has_gps,
                "has_altitude": telemetry_result.has_altitude,
                "has_orientation": telemetry_result.has_orientation,
                "missing_fields": telemetry_result.missing_fields,
                "warnings": telemetry_result.warnings,
            }
        elif expected_kind == "camera_calibration":
            try:
                parsed = json.loads(temp_path.read_text(encoding="utf-8"))
                calib = CameraCalibrationSchema(**parsed)
                metadata = calib.model_dump()
            except Exception as exc:
                raise UploadValidationError(f"Invalid camera calibration JSON: {exc}") from exc

        shutil.move(str(temp_path), str(final_path))
        rel_path = final_path.relative_to(settings.storage_dir).as_posix()
        return StoredUploadResult(
            file_id=file_id,
            file_kind=resolved_kind,
            original_filename=display_name,
            stored_rel_path=rel_path,
            mime_type=upload.content_type or "application/octet-stream",
            size_bytes=size_bytes,
            sha256=sha256_hex,
            metadata_json=metadata,
            telemetry_result=telemetry_result,
        )
    except Exception:
        if temp_path.exists():
            temp_path.unlink(missing_ok=True)
        raise


def validate_video_file(path: Path) -> dict[str, Any]:
    """Verify video file opens via OpenCV and has readable frames."""
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            raise UploadValidationError("Video file could not be opened or decoded by OpenCV.")
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        ok, frame = cap.read()
        if not ok or frame is None or width <= 0 or height <= 0:
            raise UploadValidationError("Video file has no readable frames or invalid dimensions.")
        if fps <= 0.0:
            fps = 30.0
        duration_sec = frame_count / fps if frame_count > 0 else 0.0
        return {
            "width": width,
            "height": height,
            "fps": round(fps, 3),
            "frame_count": frame_count,
            "duration_sec": round(duration_sec, 3),
        }
    finally:
        cap.release()


def validate_image_file(path: Path) -> dict[str, Any]:
    """Verify image integrity via Pillow."""
    try:
        with Image.open(path) as img:
            img.verify()
        with Image.open(path) as img:
            width, height = img.size
            fmt = img.format or path.suffix.lstrip(".").upper()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise UploadValidationError(f"Invalid or corrupted image file: {exc}") from exc

    if width <= 0 or height <= 0:
        raise UploadValidationError("Image has zero width or height.")
    return {"width": width, "height": height, "format": fmt}


def resolve_storage_path(rel_path: str, settings: Settings) -> Path:
    """Safely resolve a stored relative path within settings.storage_dir."""
    base = settings.storage_dir.resolve()
    target = (base / rel_path).resolve()
    if base not in target.parents and target != base:
        raise UploadValidationError("Forbidden storage path.", status_code=403)
    return target
