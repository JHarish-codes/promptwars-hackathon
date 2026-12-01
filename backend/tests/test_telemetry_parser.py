"""Tests for CSV and SRT UAV telemetry validation and interpolation."""

from __future__ import annotations

import pytest

from app.services.telemetry import (
    TelemetryValidationError,
    interpolate_telemetry,
    parse_csv_telemetry,
    parse_srt_telemetry,
)


def test_parse_valid_csv_and_circular_yaw_interpolation() -> None:
    csv_bytes = (
        b"timestamp_sec,latitude,longitude,altitude_agl_m,yaw_deg,gimbal_pitch_deg\n"
        b"0.0,13.0068,80.2570,80.0,350.0,-60.0\n"
        b"2.0,13.0070,80.2572,84.0,10.0,-50.0\n"
    )

    res = parse_csv_telemetry(csv_bytes)
    assert res.has_gps is True
    assert res.has_altitude is True
    assert res.has_orientation is True
    assert res.missing_fields == []
    assert len(res.points) == 2

    mid, err = interpolate_telemetry(res.points, target_sec=1.0)
    assert err is None
    assert mid is not None
    assert mid["altitude_m"] == pytest.approx(82.0, abs=1e-6)
    # Circular midpoint between 350 deg and 10 deg is 0 deg (not 180 deg!)
    assert mid["yaw_deg"] == pytest.approx(0.0, abs=1e-6) or mid["yaw_deg"] == pytest.approx(360.0, abs=1e-6)
    assert mid["gimbal_pitch_deg"] == pytest.approx(-55.0, abs=1e-6)

    # Reject extrapolation far beyond telemetry span
    far, far_err = interpolate_telemetry(res.points, target_sec=20.0, max_gap_sec=3.0)
    assert far is None
    assert far_err == "telemetry_time_gap_exceeded"


def test_parse_dji_srt_and_legacy_srt() -> None:
    srt_bytes = (
        b"1\n"
        b"00:00:00,000 --> 00:00:01,000\n"
        b"FrameCnt: 1, DiffTime: 1000ms 2026-12-01T09:30:00Z\n"
        b"[latitude: 13.006800] [longitude: 80.257000] [rel_alt: 85.00 abs_alt: 90.00] "
        b"[gimbal_yaw: 45.0] [gimbal_pitch: -55.0] [gimbal_roll: 0.0]\n\n"
        b"2\n"
        b"00:00:01,000 --> 00:00:02,000\n"
        b"GPS (80.257500, 13.007200, 86.5)\n"
    )

    res = parse_srt_telemetry(srt_bytes)
    assert len(res.points) == 2
    assert res.points[0].latitude == pytest.approx(13.0068)
    assert res.points[0].gimbal_pitch_deg == pytest.approx(-55.0)
    assert res.points[1].longitude == pytest.approx(80.2575)


@pytest.mark.parametrize(
    "bad_csv",
    [
        b"",
        b"timestamp_sec,altitude_agl_m\n0.0,80.0\n",  # missing lat/lon
        b"latitude,longitude\n13.0,80.2\n",  # missing timestamp/frame
        b"timestamp_sec,latitude,longitude\n0.0,95.0,80.2\n",  # lat > 90
        b"timestamp_sec,latitude,longitude,altitude_agl_m\n0.0,13.0,80.2,-5.0\n",  # negative AGL
        b"timestamp_sec,latitude,longitude\n0.0,nan,80.2\n",  # NaN
    ],
)
def test_invalid_csv_rejected(bad_csv: bytes) -> None:
    with pytest.raises(TelemetryValidationError):
        parse_csv_telemetry(bad_csv)


def test_missing_orientation_reported_honestly() -> None:
    csv_bytes = b"timestamp_sec,latitude,longitude,altitude_agl_m\n0.0,13.0068,80.2570,80.0\n"
    res = parse_csv_telemetry(csv_bytes)
    assert res.has_gps is True
    assert res.has_altitude is True
    assert res.has_orientation is False
    assert "yaw_deg" in res.missing_fields
    assert "pitch_deg" in res.missing_fields
