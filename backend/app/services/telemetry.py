"""Telemetry parsing (CSV & SRT), validation, and timestamp interpolation."""

from __future__ import annotations

import csv
import io
import math
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


class TelemetryValidationError(ValueError):
    """Raised when uploaded telemetry fails structural or domain validation."""


@dataclass
class ParsedTelemetryPoint:
    seq_index: int
    timestamp_sec: float
    timestamp_utc: str | None
    latitude: float | None
    longitude: float | None
    altitude_m: float | None
    altitude_ref: str
    ground_elev_m: float
    yaw_deg: float | None
    pitch_deg: float | None
    roll_deg: float | None
    gimbal_yaw_deg: float | None
    gimbal_pitch_deg: float | None
    gimbal_roll_deg: float | None
    gimbal_mode: str
    source_format: str


@dataclass
class TelemetryParseResult:
    points: list[ParsedTelemetryPoint]
    source_format: str
    missing_fields: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    duration_sec: float = 0.0
    has_gps: bool = False
    has_altitude: bool = False
    has_orientation: bool = False


_COL_ALIASES: dict[str, tuple[str, ...]] = {
    "timestamp_sec": ("timestamp_sec", "time_sec", "elapsed_sec", "t_sec", "sec", "seconds"),
    "timestamp_utc": ("timestamp_utc", "datetime", "utc_time", "timestamp", "time"),
    "frame_index": ("frame_index", "frame", "frame_num"),
    "latitude": ("latitude", "lat", "drone_lat", "gps_lat"),
    "longitude": ("longitude", "lon", "lng", "long", "drone_lon", "gps_lon"),
    "altitude_agl": (
        "altitude_agl_m",
        "alt_agl_m",
        "alt_agl",
        "rel_alt_m",
        "rel_alt",
        "relative_altitude",
        "agl_m",
    ),
    "altitude_msl": ("altitude_msl_m", "alt_msl_m", "alt_msl", "abs_alt", "altitude_m", "alt_m", "alt", "altitude"),
    "ground_elev_m": ("ground_elev_m", "terrain_elev_m", "dem_elev_m", "ground_elevation_m"),
    "yaw_deg": ("yaw_deg", "yaw", "heading_deg", "heading", "drone_yaw"),
    "pitch_deg": ("pitch_deg", "pitch", "drone_pitch"),
    "roll_deg": ("roll_deg", "roll", "drone_roll"),
    "gimbal_yaw_deg": ("gimbal_yaw_deg", "gimbal_yaw", "cam_yaw_deg"),
    "gimbal_pitch_deg": ("gimbal_pitch_deg", "gimbal_pitch", "cam_pitch_deg"),
    "gimbal_roll_deg": ("gimbal_roll_deg", "gimbal_roll", "cam_roll_deg"),
    "gimbal_mode": ("gimbal_mode",),
}


def _parse_float(raw: str | None, field_name: str, row_num: int) -> float | None:
    if raw is None:
        return None
    text = raw.strip()
    if not text or text.lower() in {"na", "n/a", "null", "none", ""}:
        return None
    try:
        val = float(text)
    except ValueError as exc:
        raise TelemetryValidationError(
            f"Row {row_num}: invalid numeric value '{text}' for column '{field_name}'."
        ) from exc
    if not math.isfinite(val):
        raise TelemetryValidationError(f"Row {row_num}: non-finite value '{text}' for column '{field_name}'.")
    return val


def _parse_iso_timestamp(raw: str) -> datetime | None:
    text = raw.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _validate_coordinates(lat: float | None, lon: float | None, alt: float | None, alt_ref: str, row_num: int) -> None:
    if lat is not None and not (-90.0 <= lat <= 90.0):
        raise TelemetryValidationError(f"Row {row_num}: latitude {lat} out of valid range [-90, 90].")
    if lon is not None and not (-180.0 <= lon <= 180.0):
        raise TelemetryValidationError(f"Row {row_num}: longitude {lon} out of valid range [-180, 180].")
    if alt is not None and alt_ref == "agl" and alt < 0.0:
        raise TelemetryValidationError(f"Row {row_num}: AGL altitude {alt} m cannot be negative.")
    if alt is not None and alt > 15000.0:
        raise TelemetryValidationError(f"Row {row_num}: altitude {alt} m exceeds plausible UAV limit (15000 m).")


def parse_csv_telemetry(raw_bytes: bytes, default_fps: float = 30.0) -> TelemetryParseResult:
    """Parse and strictly validate UAV CSV flight telemetry."""
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise TelemetryValidationError("CSV telemetry must be UTF-8 encoded text.") from exc

    stripped = text.strip()
    if not stripped:
        raise TelemetryValidationError("CSV telemetry file is empty.")

    reader = csv.DictReader(io.StringIO(stripped))
    if not reader.fieldnames:
        raise TelemetryValidationError("CSV telemetry header row is missing.")

    norm_map: dict[str, str] = {}
    raw_headers = {h.strip().lower(): h for h in reader.fieldnames if h}
    for canonical, aliases in _COL_ALIASES.items():
        for alias in aliases:
            if alias in raw_headers:
                norm_map[canonical] = raw_headers[alias]
                break

    if "latitude" not in norm_map or "longitude" not in norm_map:
        raise TelemetryValidationError(
            "CSV telemetry must include 'latitude' (or 'lat') and 'longitude' (or 'lon') columns."
        )
    if "timestamp_sec" not in norm_map and "timestamp_utc" not in norm_map and "frame_index" not in norm_map:
        raise TelemetryValidationError(
            "CSV telemetry must include a time reference ('timestamp_sec', 'timestamp_utc', or 'frame_index')."
        )

    rows = list(reader)
    if not rows:
        raise TelemetryValidationError("CSV telemetry contains a header but zero data rows.")

    points: list[ParsedTelemetryPoint] = []
    t0_utc: datetime | None = None
    warnings: list[str] = []

    for idx, row in enumerate(rows, start=1):
        lat = _parse_float(row.get(norm_map["latitude"]), "latitude", idx)
        lon = _parse_float(row.get(norm_map["longitude"]), "longitude", idx)

        alt_agl = (
            _parse_float(row.get(norm_map["altitude_agl"]), "altitude_agl", idx) if "altitude_agl" in norm_map else None
        )
        alt_msl = (
            _parse_float(row.get(norm_map["altitude_msl"]), "altitude_msl", idx) if "altitude_msl" in norm_map else None
        )
        if alt_agl is not None:
            alt_val = alt_agl
            alt_ref = "agl"
        else:
            alt_val = alt_msl
            alt_ref = "msl"

        ground_elev = (
            _parse_float(row.get(norm_map["ground_elev_m"]), "ground_elev_m", idx) or 0.0
            if "ground_elev_m" in norm_map
            else 0.0
        )
        _validate_coordinates(lat, lon, alt_val, alt_ref, idx)

        ts_utc_raw = row.get(norm_map["timestamp_utc"], "").strip() if "timestamp_utc" in norm_map else None
        ts_sec: float | None = None
        if "timestamp_sec" in norm_map:
            ts_sec = _parse_float(row.get(norm_map["timestamp_sec"]), "timestamp_sec", idx)
        elif ts_utc_raw:
            parsed_dt = _parse_iso_timestamp(ts_utc_raw)
            if parsed_dt is not None:
                if t0_utc is None:
                    t0_utc = parsed_dt
                ts_sec = (parsed_dt - t0_utc).total_seconds()
            else:
                ts_sec = _parse_float(ts_utc_raw, "timestamp_utc", idx)
        if ts_sec is None and "frame_index" in norm_map:
            fidx = _parse_float(row.get(norm_map["frame_index"]), "frame_index", idx)
            if fidx is not None:
                ts_sec = fidx / max(default_fps, 1.0)
        if ts_sec is None or ts_sec < 0.0:
            raise TelemetryValidationError(f"Row {idx}: missing or negative timestamp_sec.")

        yaw = _parse_float(row.get(norm_map["yaw_deg"]), "yaw_deg", idx) if "yaw_deg" in norm_map else None
        pitch = _parse_float(row.get(norm_map["pitch_deg"]), "pitch_deg", idx) if "pitch_deg" in norm_map else None
        roll = _parse_float(row.get(norm_map["roll_deg"]), "roll_deg", idx) if "roll_deg" in norm_map else None
        g_yaw = (
            _parse_float(row.get(norm_map["gimbal_yaw_deg"]), "gimbal_yaw_deg", idx)
            if "gimbal_yaw_deg" in norm_map
            else None
        )
        g_pitch = (
            _parse_float(row.get(norm_map["gimbal_pitch_deg"]), "gimbal_pitch_deg", idx)
            if "gimbal_pitch_deg" in norm_map
            else None
        )
        g_roll = (
            _parse_float(row.get(norm_map["gimbal_roll_deg"]), "gimbal_roll_deg", idx)
            if "gimbal_roll_deg" in norm_map
            else None
        )
        g_mode_raw = (row.get(norm_map["gimbal_mode"], "") or "").strip() if "gimbal_mode" in norm_map else ""
        g_mode = g_mode_raw if g_mode_raw in {"absolute_ned", "body_relative"} else "absolute_ned"

        points.append(
            ParsedTelemetryPoint(
                seq_index=idx - 1,
                timestamp_sec=ts_sec,
                timestamp_utc=ts_utc_raw or None,
                latitude=lat,
                longitude=lon,
                altitude_m=alt_val,
                altitude_ref=alt_ref,
                ground_elev_m=ground_elev,
                yaw_deg=yaw,
                pitch_deg=pitch,
                roll_deg=roll,
                gimbal_yaw_deg=g_yaw,
                gimbal_pitch_deg=g_pitch,
                gimbal_roll_deg=g_roll,
                gimbal_mode=g_mode,
                source_format="csv",
            )
        )

    points.sort(key=lambda p: p.timestamp_sec)
    return _summarize_points(points, source_format="csv", warnings=warnings)


_SRT_TIME_RE = re.compile(r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})")
_BRACKET_KV_RE = re.compile(r"\[([a-zA-Z0-9_]+)\s*:\s*([^\]]+)\]")
_LEGACY_GPS_RE = re.compile(
    r"GPS\s*\(\s*([-+]?\d+(?:\.\d+)?)\s*,\s*([-+]?\d+(?:\.\d+)?)\s*,\s*([-+]?\d+(?:\.\d+)?)\s*\)"
)


def _srt_time_to_sec(h: str, m: str, s: str, ms: str) -> float:
    return int(h) * 3600.0 + int(m) * 60.0 + int(s) + int(ms) / 1000.0


def parse_srt_telemetry(raw_bytes: bytes) -> TelemetryParseResult:
    """Parse DJI/UAV SRT subtitle telemetry blocks."""
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise TelemetryValidationError("SRT telemetry must be UTF-8 encoded text.") from exc

    blocks = [b.strip() for b in re.split(r"\r?\n\r?\n+", text.strip()) if b.strip()]
    if not blocks:
        raise TelemetryValidationError("SRT telemetry file contains no subtitle blocks.")

    points: list[ParsedTelemetryPoint] = []
    warnings: list[str] = []

    for block_idx, block in enumerate(blocks, start=1):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        time_match = None
        body_start = 1
        for i, line in enumerate(lines[:3]):
            m = _SRT_TIME_RE.search(line)
            if m:
                time_match = m
                body_start = i + 1
                break
        if not time_match:
            raise TelemetryValidationError(
                f"SRT block {block_idx}: invalid or missing SRT timestamp range (HH:MM:SS,mmm --> HH:MM:SS,mmm)."
            )

        ts_sec = _srt_time_to_sec(time_match.group(1), time_match.group(2), time_match.group(3), time_match.group(4))
        body = " ".join(lines[body_start:])

        kv_pairs: dict[str, str] = {k.lower(): v.strip() for k, v in _BRACKET_KV_RE.findall(body)}
        lat = _parse_float(kv_pairs.get("latitude") or kv_pairs.get("lat"), "latitude", block_idx)
        lon = _parse_float(kv_pairs.get("longitude") or kv_pairs.get("lon"), "longitude", block_idx)

        alt_val: float | None = None
        alt_ref = "agl"
        rel_alt_raw = kv_pairs.get("rel_alt") or kv_pairs.get("altitude_agl")
        if rel_alt_raw:
            # Handle DJI format: "[rel_alt: 85.200 abs_alt: 92.400]"
            first_num = rel_alt_raw.split()[0]
            alt_val = _parse_float(first_num, "rel_alt", block_idx)
            alt_ref = "agl"
        elif "abs_alt" in kv_pairs or "altitude" in kv_pairs:
            raw_alt = (kv_pairs.get("abs_alt") or kv_pairs.get("altitude") or "").split()[0]
            alt_val = _parse_float(raw_alt, "altitude", block_idx)
            alt_ref = "msl"

        if lat is None and lon is None:
            legacy = _LEGACY_GPS_RE.search(body)
            if legacy:
                lon = _parse_float(legacy.group(1), "longitude", block_idx)
                lat = _parse_float(legacy.group(2), "latitude", block_idx)
                if alt_val is None:
                    alt_val = _parse_float(legacy.group(3), "altitude", block_idx)
                    alt_ref = "agl"

        _validate_coordinates(lat, lon, alt_val, alt_ref, block_idx)

        yaw = _parse_float(kv_pairs.get("yaw") or kv_pairs.get("yaw_deg"), "yaw", block_idx)
        pitch = _parse_float(kv_pairs.get("pitch") or kv_pairs.get("pitch_deg"), "pitch", block_idx)
        roll = _parse_float(kv_pairs.get("roll") or kv_pairs.get("roll_deg"), "roll", block_idx)
        g_yaw = _parse_float(kv_pairs.get("gimbal_yaw") or kv_pairs.get("gb_yaw"), "gimbal_yaw", block_idx)
        g_pitch = _parse_float(kv_pairs.get("gimbal_pitch") or kv_pairs.get("gb_pitch"), "gimbal_pitch", block_idx)
        g_roll = _parse_float(kv_pairs.get("gimbal_roll") or kv_pairs.get("gb_roll"), "gimbal_roll", block_idx)

        iso_match = re.search(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?", body)
        ts_utc = iso_match.group(0) if iso_match else None

        points.append(
            ParsedTelemetryPoint(
                seq_index=block_idx - 1,
                timestamp_sec=ts_sec,
                timestamp_utc=ts_utc,
                latitude=lat,
                longitude=lon,
                altitude_m=alt_val,
                altitude_ref=alt_ref,
                ground_elev_m=0.0,
                yaw_deg=yaw,
                pitch_deg=pitch,
                roll_deg=roll,
                gimbal_yaw_deg=g_yaw,
                gimbal_pitch_deg=g_pitch,
                gimbal_roll_deg=g_roll,
                gimbal_mode="absolute_ned",
                source_format="srt",
            )
        )

    if not points:
        raise TelemetryValidationError("No telemetry records could be extracted from SRT file.")
    if not any(p.latitude is not None and p.longitude is not None for p in points):
        raise TelemetryValidationError(
            "SRT telemetry parsed successfully but contains no valid GPS coordinates (latitude/longitude)."
        )

    points.sort(key=lambda p: p.timestamp_sec)
    return _summarize_points(points, source_format="srt", warnings=warnings)


def _summarize_points(
    points: list[ParsedTelemetryPoint],
    source_format: str,
    warnings: list[str],
) -> TelemetryParseResult:
    has_gps = any(p.latitude is not None and p.longitude is not None for p in points)
    has_altitude = any(p.altitude_m is not None for p in points)
    has_yaw = any(p.gimbal_yaw_deg is not None or p.yaw_deg is not None for p in points)
    has_pitch = any(p.gimbal_pitch_deg is not None or p.pitch_deg is not None for p in points)

    missing_fields: list[str] = []
    if not has_gps:
        missing_fields.append("gps_coordinates")
    if not has_altitude:
        missing_fields.append("altitude_m")
    if not has_yaw:
        missing_fields.append("yaw_deg")
    if not has_pitch:
        missing_fields.append("pitch_deg")

    if not has_altitude:
        warnings.append("Altitude missing from telemetry: detections will remain ungeoreferenced.")
    if not (has_yaw and has_pitch):
        warnings.append(
            "Camera orientation (yaw/pitch) missing: georeferencing requires nadir fallback "
            "(marked 'approximate') or stays 'ungeoreferenced'."
        )

    duration = max((p.timestamp_sec for p in points), default=0.0) - min((p.timestamp_sec for p in points), default=0.0)
    return TelemetryParseResult(
        points=points,
        source_format=source_format,
        missing_fields=missing_fields,
        warnings=warnings,
        duration_sec=duration,
        has_gps=has_gps,
        has_altitude=has_altitude,
        has_orientation=has_yaw and has_pitch,
    )


def _lerp(a: float | None, b: float | None, alpha: float) -> float | None:
    if a is None or b is None:
        return a if a is not None else b
    return a + (b - a) * alpha


def _lerp_angle_deg(a: float | None, b: float | None, alpha: float) -> float | None:
    if a is None or b is None:
        return a if a is not None else b
    diff = ((b - a + 180.0) % 360.0) - 180.0
    return (a + alpha * diff) % 360.0


def interpolate_telemetry(
    points: list[Any],
    target_sec: float,
    max_gap_sec: float = 5.0,
) -> tuple[dict[str, Any] | None, str | None]:
    """Interpolate UAV telemetry at target_sec without extrapolating past max_gap_sec."""
    if not points:
        return None, "missing_telemetry"

    # Points are assumed sorted by timestamp_sec
    first_t = points[0].timestamp_sec
    last_t = points[-1].timestamp_sec
    if target_sec < first_t - max_gap_sec or target_sec > last_t + max_gap_sec:
        return None, "telemetry_time_gap_exceeded"

    if target_sec <= first_t:
        p0 = points[0]
        return _point_to_dict(p0), None
    if target_sec >= last_t:
        p_last = points[-1]
        return _point_to_dict(p_last), None

    # Binary search bracketing points
    lo, hi = 0, len(points) - 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if points[mid].timestamp_sec <= target_sec:
            lo = mid
        else:
            hi = mid

    p1, p2 = points[lo], points[hi]
    dt = p2.timestamp_sec - p1.timestamp_sec
    if dt > max_gap_sec * 2.0:
        return None, "telemetry_sampling_gap_too_large"
    alpha = 0.0 if dt <= 1e-9 else (target_sec - p1.timestamp_sec) / dt

    return {
        "timestamp_sec": target_sec,
        "timestamp_utc": p1.timestamp_utc if alpha < 0.5 else p2.timestamp_utc,
        "latitude": _lerp(p1.latitude, p2.latitude, alpha),
        "longitude": _lerp(p1.longitude, p2.longitude, alpha),
        "altitude_m": _lerp(p1.altitude_m, p2.altitude_m, alpha),
        "altitude_ref": p1.altitude_ref,
        "ground_elev_m": _lerp(p1.ground_elev_m, p2.ground_elev_m, alpha) or 0.0,
        "yaw_deg": _lerp_angle_deg(p1.yaw_deg, p2.yaw_deg, alpha),
        "pitch_deg": _lerp(p1.pitch_deg, p2.pitch_deg, alpha),
        "roll_deg": _lerp(p1.roll_deg, p2.roll_deg, alpha),
        "gimbal_yaw_deg": _lerp_angle_deg(p1.gimbal_yaw_deg, p2.gimbal_yaw_deg, alpha),
        "gimbal_pitch_deg": _lerp(p1.gimbal_pitch_deg, p2.gimbal_pitch_deg, alpha),
        "gimbal_roll_deg": _lerp(p1.gimbal_roll_deg, p2.gimbal_roll_deg, alpha),
        "gimbal_mode": p1.gimbal_mode,
    }, None


def _point_to_dict(p: Any) -> dict[str, Any]:
    return {
        "timestamp_sec": p.timestamp_sec,
        "timestamp_utc": p.timestamp_utc,
        "latitude": p.latitude,
        "longitude": p.longitude,
        "altitude_m": p.altitude_m,
        "altitude_ref": p.altitude_ref,
        "ground_elev_m": p.ground_elev_m,
        "yaw_deg": p.yaw_deg,
        "pitch_deg": p.pitch_deg,
        "roll_deg": p.roll_deg,
        "gimbal_yaw_deg": p.gimbal_yaw_deg,
        "gimbal_pitch_deg": p.gimbal_pitch_deg,
        "gimbal_roll_deg": p.gimbal_roll_deg,
        "gimbal_mode": p.gimbal_mode,
    }
