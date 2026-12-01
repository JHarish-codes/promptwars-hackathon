"""Tests for 3D ray-plane georeferencing engine, missing metadata handling, and synthetic validation."""

from __future__ import annotations

import pytest

from app.services.georeferencing import (
    CameraCalibration,
    default_pinhole_calibration,
    evaluate_gcps,
    geodesic_distance_m,
    georeference_pixel,
    project_ground_to_pixel,
    run_synthetic_validation,
)


def _sample_calib(distorted: bool = False) -> CameraCalibration:
    return CameraCalibration(
        fx=1100.0,
        fy=1100.0,
        cx=640.0,
        cy=360.0,
        image_width=1280,
        image_height=720,
        k1=-0.045 if distorted else 0.0,
        k2=0.012 if distorted else 0.0,
        p1=0.0004 if distorted else 0.0,
        p2=-0.0003 if distorted else 0.0,
        k3=0.0,
        gimbal_mode="absolute_ned",
    )


def test_nadir_center_ray_hits_directly_below_drone() -> None:
    calib = _sample_calib()
    tel = {
        "latitude": 13.0068,
        "longitude": 80.2570,
        "altitude_m": 100.0,
        "altitude_ref": "agl",
        "ground_elev_m": 0.0,
        "yaw_deg": 42.0,
        "pitch_deg": -90.0,
        "roll_deg": 0.0,
        "gimbal_yaw_deg": 42.0,
        "gimbal_pitch_deg": -90.0,
        "gimbal_roll_deg": 0.0,
        "gimbal_mode": "absolute_ned",
    }
    res = georeference_pixel(640.0, 360.0, tel, calib, allow_nadir_fallback=False)
    assert res.status == "georeferenced"
    assert res.latitude is not None and res.longitude is not None
    assert geodesic_distance_m(13.0068, 80.2570, res.latitude, res.longitude) < 1e-4
    assert res.slant_range_m == pytest.approx(100.0, abs=1e-4)


def test_oblique_north_and_east_ray_geometry() -> None:
    calib = _sample_calib()
    # 45 deg downward pitch facing North (yaw=0) at 100 m AGL => target should be ~100 m North
    tel_north = {
        "latitude": 13.0068,
        "longitude": 80.2570,
        "altitude_m": 100.0,
        "altitude_ref": "agl",
        "ground_elev_m": 0.0,
        "gimbal_yaw_deg": 0.0,
        "gimbal_pitch_deg": -45.0,
        "gimbal_roll_deg": 0.0,
        "gimbal_mode": "absolute_ned",
    }
    res_n = georeference_pixel(640.0, 360.0, tel_north, calib, allow_nadir_fallback=False)
    assert res_n.status == "georeferenced"
    assert res_n.latitude is not None and res_n.longitude is not None
    assert res_n.latitude > 13.0068
    assert abs(res_n.longitude - 80.2570) < 1e-6
    assert geodesic_distance_m(13.0068, 80.2570, res_n.latitude, res_n.longitude) == pytest.approx(100.0, abs=0.2)

    # Facing East (yaw=90) => target should be ~100 m East
    tel_east = {**tel_north, "gimbal_yaw_deg": 90.0}
    res_e = georeference_pixel(640.0, 360.0, tel_east, calib, allow_nadir_fallback=False)
    assert res_e.longitude is not None and res_e.latitude is not None
    assert res_e.longitude > 80.2570
    assert abs(res_e.latitude - 13.0068) < 1e-6
    assert geodesic_distance_m(13.0068, 80.2570, res_e.latitude, res_e.longitude) == pytest.approx(100.0, abs=0.2)


def test_forward_backward_roundtrip_with_lens_distortion() -> None:
    calib = _sample_calib(distorted=True)
    drone_lat, drone_lon, alt_agl = 13.0068, 80.2570, 90.0
    target_lat, target_lon = 13.00725, 80.25740
    yaw, pitch, roll = 35.0, -52.0, 1.5

    uv = project_ground_to_pixel(
        target_lat=target_lat,
        target_lon=target_lon,
        target_elev_m=0.0,
        drone_lat=drone_lat,
        drone_lon=drone_lon,
        drone_alt_agl_m=alt_agl,
        ground_elev_m=0.0,
        yaw_deg=yaw,
        pitch_deg=pitch,
        roll_deg=roll,
        calib=calib,
    )
    assert uv is not None

    tel = {
        "latitude": drone_lat,
        "longitude": drone_lon,
        "altitude_m": alt_agl,
        "altitude_ref": "agl",
        "ground_elev_m": 0.0,
        "gimbal_yaw_deg": yaw,
        "gimbal_pitch_deg": pitch,
        "gimbal_roll_deg": roll,
        "gimbal_mode": "absolute_ned",
    }
    recovered = georeference_pixel(uv[0], uv[1], tel, calib, allow_nadir_fallback=False)
    assert recovered.status == "georeferenced"
    assert recovered.latitude is not None and recovered.longitude is not None
    err_m = geodesic_distance_m(target_lat, target_lon, recovered.latitude, recovered.longitude)
    assert err_m < 1e-3


def test_missing_metadata_never_fabricates_coordinates() -> None:
    calib = _sample_calib()
    # Missing telemetry entirely
    assert georeference_pixel(640, 360, None, calib).status == "ungeoreferenced"

    # Missing altitude
    no_alt = {"latitude": 13.0, "longitude": 80.2, "altitude_m": None}
    r_no_alt = georeference_pixel(640, 360, no_alt, calib)
    assert r_no_alt.status == "ungeoreferenced"
    assert r_no_alt.latitude is None and r_no_alt.longitude is None
    assert "altitude_m" in r_no_alt.missing_metadata

    # Above-horizon ray
    sky_tel = {
        "latitude": 13.0,
        "longitude": 80.2,
        "altitude_m": 80.0,
        "gimbal_yaw_deg": 0.0,
        "gimbal_pitch_deg": 15.0,
        "gimbal_mode": "absolute_ned",
    }
    assert georeference_pixel(640, 360, sky_tel, calib).status == "ungeoreferenced"

    # Missing orientation -> approximate when fallback allowed, ungeoreferenced when disallowed
    no_orient = {"latitude": 13.0, "longitude": 80.2, "altitude_m": 80.0}
    r_approx = georeference_pixel(640, 360, no_orient, calib, allow_nadir_fallback=True)
    assert r_approx.status == "approximate"
    assert "yaw_deg" in r_approx.missing_metadata
    assert georeference_pixel(640, 360, no_orient, calib, allow_nadir_fallback=False).status == "ungeoreferenced"

    # Assumed pinhole calibration flags result as approximate
    assumed_calib = default_pinhole_calibration(1280, 720)
    full_tel = {
        "latitude": 13.0,
        "longitude": 80.2,
        "altitude_m": 80.0,
        "gimbal_yaw_deg": 0.0,
        "gimbal_pitch_deg": -60.0,
        "gimbal_mode": "absolute_ned",
    }
    r_assumed = georeference_pixel(640, 360, full_tel, assumed_calib, allow_nadir_fallback=False)
    assert r_assumed.status == "approximate"
    assert "camera_calibration" in r_assumed.missing_metadata


def test_synthetic_validation_harness_and_gcp_evaluation() -> None:
    report = run_synthetic_validation(sample_count=120, seed=42)
    assert report["sample_count"] == 120
    assert report["details_json"]["noiseless_roundtrip_max_error_m"] < 0.01
    assert report["mean_error_m"] > 0.0
    assert report["p95_error_m"] >= report["median_error_m"]
    assert report["max_error_m"] >= report["p95_error_m"]
    assert report["meets_10m_target"] is True
    assert len(report["dominant_error_sources_json"]) >= 6

    # GCP evaluator checks exact known ground points
    calib = _sample_calib()
    gcp_res = evaluate_gcps(
        observations=[
            {
                "label": "GCP-Nadir",
                "pixel_x": 640.0,
                "pixel_y": 360.0,
                "true_lat": 13.0068,
                "true_lon": 80.2570,
                "true_elev_m": 0.0,
                "drone_lat": 13.0068,
                "drone_lon": 80.2570,
                "drone_alt_agl_m": 100.0,
                "yaw_deg": 0.0,
                "pitch_deg": -90.0,
                "roll_deg": 0.0,
            }
        ],
        calib=calib,
    )
    assert gcp_res["mean_error_m"] < 1e-3
    assert gcp_res["meets_10m_target"] is True
