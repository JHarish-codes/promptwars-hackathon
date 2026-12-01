"""3D ray-plane georeferencing engine, accuracy evaluation, and synthetic validation harness."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np
from pyproj import Geod, Transformer

_TO_ECEF = Transformer.from_crs("EPSG:4979", "EPSG:4978", always_xy=True)
_FROM_ECEF = Transformer.from_crs("EPSG:4978", "EPSG:4979", always_xy=True)
_WGS84_GEOD = Geod(ellps="WGS84")

# Camera optical axis Z-fwd, X-right, Y-down -> Body FRD (X-fwd, Y-right, Z-down)
_R_CAM_TO_BODY0 = np.array(
    [
        [0.0, 0.0, 1.0],
        [1.0, 0.0, 0.0],
        [0.0, 1.0, 0.0],
    ],
    dtype=np.float64,
)

# NED (North, East, Down) <-> ENU (East, North, Up)
_R_NED_TO_ENU = np.array(
    [
        [0.0, 1.0, 0.0],
        [1.0, 0.0, 0.0],
        [0.0, 0.0, -1.0],
    ],
    dtype=np.float64,
)


@dataclass(frozen=True)
class CameraCalibration:
    fx: float
    fy: float
    cx: float
    cy: float
    image_width: int
    image_height: int
    k1: float = 0.0
    k2: float = 0.0
    p1: float = 0.0
    p2: float = 0.0
    k3: float = 0.0
    gimbal_mode: str = "absolute_ned"
    mounting_pitch_deg: float = -90.0
    mounting_yaw_deg: float = 0.0
    mounting_roll_deg: float = 0.0
    is_assumed: bool = False

    def camera_matrix(self) -> np.ndarray:
        return np.array(
            [
                [self.fx, 0.0, self.cx],
                [0.0, self.fy, self.cy],
                [0.0, 0.0, 1.0],
            ],
            dtype=np.float64,
        )

    def dist_coeffs(self) -> np.ndarray:
        return np.array([self.k1, self.k2, self.p1, self.p2, self.k3], dtype=np.float64)


def default_pinhole_calibration(
    image_width: int,
    image_height: int,
    hfov_deg: float = 78.0,
) -> CameraCalibration:
    """Create an assumed pinhole model when camera calibration JSON was not supplied."""
    fx = (image_width / 2.0) / math.tan(math.radians(hfov_deg / 2.0))
    return CameraCalibration(
        fx=fx,
        fy=fx,
        cx=image_width / 2.0,
        cy=image_height / 2.0,
        image_width=image_width,
        image_height=image_height,
        is_assumed=True,
    )


def calibration_from_dict(data: dict[str, Any], width: int, height: int) -> CameraCalibration:
    """Construct CameraCalibration from validated upload metadata."""
    scale_x = width / float(data["image_width"])
    scale_y = height / float(data["image_height"])
    return CameraCalibration(
        fx=float(data["fx"]) * scale_x,
        fy=float(data["fy"]) * scale_y,
        cx=float(data["cx"]) * scale_x,
        cy=float(data["cy"]) * scale_y,
        image_width=width,
        image_height=height,
        k1=float(data.get("k1", 0.0)),
        k2=float(data.get("k2", 0.0)),
        p1=float(data.get("p1", 0.0)),
        p2=float(data.get("p2", 0.0)),
        k3=float(data.get("k3", 0.0)),
        gimbal_mode=str(data.get("gimbal_mode", "absolute_ned")),
        mounting_pitch_deg=float(data.get("mounting_pitch_deg", -90.0)),
        mounting_yaw_deg=float(data.get("mounting_yaw_deg", 0.0)),
        mounting_roll_deg=float(data.get("mounting_roll_deg", 0.0)),
        is_assumed=False,
    )


@dataclass
class GeorefResult:
    status: str  # "georeferenced" | "approximate" | "ungeoreferenced"
    latitude: float | None = None
    longitude: float | None = None
    altitude_m: float | None = None
    slant_range_m: float | None = None
    note: str | None = None
    missing_metadata: list[str] = field(default_factory=list)


def _rot_x(rad: float) -> np.ndarray:
    c, s = math.cos(rad), math.sin(rad)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]], dtype=np.float64)


def _rot_y(rad: float) -> np.ndarray:
    c, s = math.cos(rad), math.sin(rad)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]], dtype=np.float64)


def _rot_z(rad: float) -> np.ndarray:
    c, s = math.cos(rad), math.sin(rad)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)


def _euler_zyx_ned(yaw_deg: float, pitch_deg: float, roll_deg: float) -> np.ndarray:
    """Intrinsic ZYX Tait-Bryan rotation matrix (yaw clockwise from North, pitch nose-up, roll right-down)."""
    return _rot_z(math.radians(yaw_deg)) @ _rot_y(math.radians(pitch_deg)) @ _rot_x(math.radians(roll_deg))


def _ecef_to_enu_matrix(lat_deg: float, lon_deg: float) -> np.ndarray:
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    east = np.array([-math.sin(lon), math.cos(lon), 0.0], dtype=np.float64)
    north = np.array(
        [-math.sin(lat) * math.cos(lon), -math.sin(lat) * math.sin(lon), math.cos(lat)],
        dtype=np.float64,
    )
    up = np.array(
        [math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat)],
        dtype=np.float64,
    )
    return np.vstack([east, north, up])


def _resolve_camera_to_ned_matrix(
    telemetry: dict[str, Any],
    calib: CameraCalibration,
    allow_nadir_fallback: bool,
) -> tuple[np.ndarray | None, list[str], list[str]]:
    """Build rotation matrix from camera frame to NED, explicitly tracking missing orientation."""
    missing: list[str] = []
    notes: list[str] = []

    g_mode = telemetry.get("gimbal_mode") or calib.gimbal_mode or "absolute_ned"
    d_yaw = telemetry.get("yaw_deg")
    d_pitch = telemetry.get("pitch_deg")
    d_roll = telemetry.get("roll_deg")
    g_yaw = telemetry.get("gimbal_yaw_deg")
    g_pitch = telemetry.get("gimbal_pitch_deg")
    g_roll = telemetry.get("gimbal_roll_deg")

    if g_mode == "body_relative":
        if d_yaw is None:
            missing.append("yaw_deg")
        if d_pitch is None and g_pitch is None:
            missing.append("pitch_deg")
        if missing:
            if not allow_nadir_fallback:
                return None, missing, ["Missing drone orientation for body-relative gimbal."]
            notes.append("Missing drone orientation; assumed level nadir (-90 deg pitch, 0 deg yaw).")
            eff_yaw = float(d_yaw or 0.0)
            return _euler_zyx_ned(eff_yaw, -90.0, 0.0) @ _R_CAM_TO_BODY0, missing, notes

        r_drone = _euler_zyx_ned(float(d_yaw), float(d_pitch or 0.0), float(d_roll or 0.0))
        rel_yaw = float(g_yaw if g_yaw is not None else calib.mounting_yaw_deg)
        rel_pitch = float(g_pitch if g_pitch is not None else calib.mounting_pitch_deg)
        rel_roll = float(g_roll if g_roll is not None else calib.mounting_roll_deg)
        r_mount = _euler_zyx_ned(rel_yaw, rel_pitch, rel_roll)
        return r_drone @ r_mount @ _R_CAM_TO_BODY0, missing, notes

    # absolute_ned mode (standard stabilized gimbal)
    eff_yaw = g_yaw if g_yaw is not None else d_yaw
    eff_pitch = g_pitch if g_pitch is not None else d_pitch
    eff_roll = g_roll if g_roll is not None else (d_roll if d_roll is not None else 0.0)

    if eff_yaw is None:
        missing.append("yaw_deg")
    if eff_pitch is None:
        missing.append("pitch_deg")

    if missing:
        if not allow_nadir_fallback:
            return None, missing, ["Missing camera/drone orientation and nadir fallback disabled."]
        notes.append(
            f"Missing orientation ({', '.join(missing)}); assumed nadir fallback "
            f"(pitch=-90 deg, yaw={eff_yaw or 0.0:.1f} deg)."
        )
        fallback_yaw = float(eff_yaw if eff_yaw is not None else 0.0)
        fallback_pitch = float(eff_pitch if eff_pitch is not None else -90.0)
        return _euler_zyx_ned(fallback_yaw, fallback_pitch, float(eff_roll)) @ _R_CAM_TO_BODY0, missing, notes

    return _euler_zyx_ned(float(eff_yaw), float(eff_pitch), float(eff_roll)) @ _R_CAM_TO_BODY0, missing, notes


def georeference_pixel(
    pixel_x: float,
    pixel_y: float,
    telemetry: dict[str, Any] | None,
    calib: CameraCalibration,
    allow_nadir_fallback: bool = True,
    max_slant_range_m: float = 5000.0,
) -> GeorefResult:
    """
    Back-project a pixel detection (bottom-center of ground bbox) onto the local ground plane
    and transform via ENU -> ECEF -> WGS84 using pyproj.
    Never approximates coordinates via lat/lon linear offsets and never fabricates coordinates.
    """
    if telemetry is None:
        return GeorefResult(
            status="ungeoreferenced",
            note="No synchronized telemetry available at detection timestamp.",
            missing_metadata=["telemetry"],
        )

    lat = telemetry.get("latitude")
    lon = telemetry.get("longitude")
    alt = telemetry.get("altitude_m")
    alt_ref = telemetry.get("altitude_ref", "agl")
    ground_elev = float(telemetry.get("ground_elev_m") or 0.0)

    missing_core: list[str] = []
    if lat is None or lon is None:
        missing_core.append("gps_coordinates")
    if alt is None:
        missing_core.append("altitude_m")

    if missing_core:
        return GeorefResult(
            status="ungeoreferenced",
            note=f"Cannot georeference: missing {', '.join(missing_core)}.",
            missing_metadata=missing_core,
        )

    alt_agl = float(alt) if alt_ref == "agl" else float(alt) - ground_elev
    if alt_agl <= 0.1:
        return GeorefResult(
            status="ungeoreferenced",
            note=f"Drone height above ground ({alt_agl:.2f} m) must be positive for ray intersection.",
            missing_metadata=["positive_altitude_agl"],
        )

    r_cam_to_ned, missing_orient, notes = _resolve_camera_to_ned_matrix(
        telemetry=telemetry,
        calib=calib,
        allow_nadir_fallback=allow_nadir_fallback,
    )
    if r_cam_to_ned is None:
        return GeorefResult(
            status="ungeoreferenced",
            note="; ".join(notes),
            missing_metadata=missing_orient,
        )

    missing_all = list(missing_orient)
    if calib.is_assumed:
        missing_all.append("camera_calibration")
        notes.append("Using assumed 78 deg HFOV pinhole camera model (no distortion calibration).")

    # Step 1-3: Pixel -> undistorted normalized camera coordinates -> unit ray
    pts = np.array([[[float(pixel_x), float(pixel_y)]]], dtype=np.float64)
    undist = cv2.undistortPoints(pts, calib.camera_matrix(), calib.dist_coeffs())
    x_n, y_n = float(undist[0, 0, 0]), float(undist[0, 0, 1])
    ray_cam = np.array([x_n, y_n, 1.0], dtype=np.float64)
    ray_cam /= np.linalg.norm(ray_cam)

    # Step 4-6: Camera ray -> NED -> local ENU
    ray_enu = _R_NED_TO_ENU @ (r_cam_to_ned @ ray_cam)

    # Step 7: Ray intersection with local ground plane U = 0 from O_enu = [0, 0, alt_agl]
    if ray_enu[2] >= -1e-4:
        return GeorefResult(
            status="ungeoreferenced",
            note="Viewing ray points at or above horizon; no valid ground intersection.",
            missing_metadata=missing_all,
        )

    slant_t = -alt_agl / float(ray_enu[2])
    if slant_t <= 0.0 or slant_t > max_slant_range_m:
        return GeorefResult(
            status="ungeoreferenced",
            note=f"Ground intersection slant range ({slant_t:.1f} m) exceeds {max_slant_range_m:.0f} m threshold.",
            missing_metadata=missing_all,
        )

    p_enu = np.array([0.0, 0.0, alt_agl], dtype=np.float64) + slant_t * ray_enu

    # Step 8: Local ENU -> ECEF -> WGS84 geodetic coordinates via pyproj
    ox, oy, oz = _TO_ECEF.transform(float(lon), float(lat), ground_elev)
    r_ecef_to_enu = _ecef_to_enu_matrix(float(lat), float(lon))
    p_ecef = np.array([ox, oy, oz], dtype=np.float64) + (r_ecef_to_enu.T @ p_enu)
    target_lon, target_lat, target_alt = _FROM_ECEF.transform(float(p_ecef[0]), float(p_ecef[1]), float(p_ecef[2]))

    status = "approximate" if missing_all else "georeferenced"
    return GeorefResult(
        status=status,
        latitude=float(target_lat),
        longitude=float(target_lon),
        altitude_m=float(target_alt),
        slant_range_m=float(slant_t),
        note="; ".join(notes) if notes else None,
        missing_metadata=missing_all,
    )


def project_ground_to_pixel(
    target_lat: float,
    target_lon: float,
    target_elev_m: float,
    drone_lat: float,
    drone_lon: float,
    drone_alt_agl_m: float,
    ground_elev_m: float,
    yaw_deg: float,
    pitch_deg: float,
    roll_deg: float,
    calib: CameraCalibration,
    gimbal_mode: str = "absolute_ned",
) -> tuple[float, float] | None:
    """Forward-project a known WGS84 ground point into image pixel coordinates (u, v)."""
    telemetry = {
        "latitude": drone_lat,
        "longitude": drone_lon,
        "altitude_m": drone_alt_agl_m,
        "altitude_ref": "agl",
        "ground_elev_m": ground_elev_m,
        "yaw_deg": yaw_deg,
        "pitch_deg": pitch_deg,
        "roll_deg": roll_deg,
        "gimbal_yaw_deg": yaw_deg if gimbal_mode == "absolute_ned" else None,
        "gimbal_pitch_deg": pitch_deg if gimbal_mode == "absolute_ned" else None,
        "gimbal_roll_deg": roll_deg if gimbal_mode == "absolute_ned" else None,
        "gimbal_mode": gimbal_mode,
    }
    r_cam_to_ned, _, _ = _resolve_camera_to_ned_matrix(
        telemetry=telemetry,
        calib=calib,
        allow_nadir_fallback=False,
    )
    if r_cam_to_ned is None:
        return None

    gx, gy, gz = _TO_ECEF.transform(drone_lon, drone_lat, ground_elev_m)
    r_ecef_to_enu = _ecef_to_enu_matrix(drone_lat, drone_lon)
    o_uav_ecef = np.array([gx, gy, gz], dtype=np.float64) + (
        r_ecef_to_enu.T @ np.array([0.0, 0.0, drone_alt_agl_m], dtype=np.float64)
    )

    tx, ty, tz = _TO_ECEF.transform(target_lon, target_lat, target_elev_m)
    p_target_ecef = np.array([tx, ty, tz], dtype=np.float64)

    p_enu = r_ecef_to_enu @ (p_target_ecef - o_uav_ecef)
    p_ned = _R_NED_TO_ENU.T @ p_enu
    p_cam = r_cam_to_ned.T @ p_ned
    if p_cam[2] <= 0.1:
        return None

    img_pts, _ = cv2.projectPoints(
        p_cam.reshape(1, 1, 3),
        np.zeros((3, 1), dtype=np.float64),
        np.zeros((3, 1), dtype=np.float64),
        calib.camera_matrix(),
        calib.dist_coeffs(),
    )
    return float(img_pts[0, 0, 0]), float(img_pts[0, 0, 1])


def geodesic_distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute exact WGS84 geodesic horizontal distance in meters."""
    _, _, dist_m = _WGS84_GEOD.inv(lon1, lat1, lon2, lat2)
    return float(dist_m)


def _offset_latlon_meters(lat_deg: float, lon_deg: float, east_m: float, north_m: float) -> tuple[float, float]:
    """Shift a WGS84 point by exact ENU east/north meters via pyproj ECEF transform."""
    ox, oy, oz = _TO_ECEF.transform(lon_deg, lat_deg, 0.0)
    r_ecef_to_enu = _ecef_to_enu_matrix(lat_deg, lon_deg)
    p_ecef = np.array([ox, oy, oz], dtype=np.float64) + (
        r_ecef_to_enu.T @ np.array([east_m, north_m, 0.0], dtype=np.float64)
    )
    out_lon, out_lat, _ = _FROM_ECEF.transform(float(p_ecef[0]), float(p_ecef[1]), float(p_ecef[2]))
    return float(out_lat), float(out_lon)


def _error_summary(errors: list[float]) -> dict[str, float]:
    arr = np.array(errors, dtype=np.float64)
    return {
        "mean_error_m": round(float(np.mean(arr)), 4),
        "median_error_m": round(float(np.median(arr)), 4),
        "p95_error_m": round(float(np.percentile(arr, 95)), 4),
        "max_error_m": round(float(np.max(arr)), 4),
    }


def run_synthetic_validation(
    sample_count: int = 200,
    seed: int = 42,
    altitude_agl_m: float = 85.0,
    gimbal_pitch_deg: float = -55.0,
    gnss_sigma_m: float = 1.8,
    altitude_sigma_m: float = 1.2,
    yaw_sigma_deg: float = 1.5,
    pitch_sigma_deg: float = 0.7,
    roll_sigma_deg: float = 0.6,
    pixel_sigma_px: float = 2.5,
) -> dict[str, Any]:
    """
    Synthetic georeferencing validation harness:
    1. Generates UAV flight poses and true WGS84 ground targets within the FOV.
    2. Projects ground points forward into pixels using calibrated intrinsics + Brown-Conrady distortion.
    3. Perturbs GNSS, altitude, yaw, pitch, roll, and pixel localization with zero-mean Gaussian noise.
    4. Back-projects noisy observations and measures WGS84 geodesic error.
    5. Runs single-factor sensitivity ablations to identify dominant error sources quantitatively.
    """
    rng = np.random.default_rng(seed)
    base_lat, base_lon = 13.0068, 80.2570
    calib = CameraCalibration(
        fx=1100.0,
        fy=1100.0,
        cx=640.0,
        cy=360.0,
        image_width=1280,
        image_height=720,
        k1=-0.045,
        k2=0.012,
        p1=0.0004,
        p2=-0.0003,
        k3=0.0,
        gimbal_mode="absolute_ned",
    )

    poses_and_targets: list[dict[str, Any]] = []
    attempts = 0
    while len(poses_and_targets) < sample_count and attempts < sample_count * 10:
        attempts += 1
        d_east = float(rng.uniform(-300.0, 300.0))
        d_north = float(rng.uniform(-300.0, 300.0))
        d_lat, d_lon = _offset_latlon_meters(base_lat, base_lon, d_east, d_north)
        alt_true = float(altitude_agl_m + rng.uniform(-8.0, 8.0))
        yaw_true = float(rng.uniform(0.0, 360.0))
        pitch_true = float(gimbal_pitch_deg + rng.uniform(-5.0, 5.0))
        roll_true = float(rng.uniform(-2.0, 2.0))

        # Sample a visible pixel inside central 85% of frame, then round-trip to get exact ground truth
        u_sample = float(rng.uniform(calib.image_width * 0.08, calib.image_width * 0.92))
        v_sample = float(rng.uniform(calib.image_height * 0.12, calib.image_height * 0.92))
        true_tel = {
            "latitude": d_lat,
            "longitude": d_lon,
            "altitude_m": alt_true,
            "altitude_ref": "agl",
            "ground_elev_m": 0.0,
            "yaw_deg": yaw_true,
            "pitch_deg": pitch_true,
            "roll_deg": roll_true,
            "gimbal_yaw_deg": yaw_true,
            "gimbal_pitch_deg": pitch_true,
            "gimbal_roll_deg": roll_true,
            "gimbal_mode": "absolute_ned",
        }
        gt_geo = georeference_pixel(u_sample, v_sample, true_tel, calib, allow_nadir_fallback=False)
        if gt_geo.status != "georeferenced" or gt_geo.latitude is None or gt_geo.longitude is None:
            continue

        # Re-project ground truth into pixel coordinates via forward camera model
        uv_proj = project_ground_to_pixel(
            target_lat=gt_geo.latitude,
            target_lon=gt_geo.longitude,
            target_elev_m=0.0,
            drone_lat=d_lat,
            drone_lon=d_lon,
            drone_alt_agl_m=alt_true,
            ground_elev_m=0.0,
            yaw_deg=yaw_true,
            pitch_deg=pitch_true,
            roll_deg=roll_true,
            calib=calib,
            gimbal_mode="absolute_ned",
        )
        if uv_proj is None:
            continue

        poses_and_targets.append(
            {
                "drone_lat": d_lat,
                "drone_lon": d_lon,
                "alt_true": alt_true,
                "yaw_true": yaw_true,
                "pitch_true": pitch_true,
                "roll_true": roll_true,
                "gt_lat": gt_geo.latitude,
                "gt_lon": gt_geo.longitude,
                "u_true": uv_proj[0],
                "v_true": uv_proj[1],
                "gnss_e_noise": float(rng.normal(0.0, gnss_sigma_m)),
                "gnss_n_noise": float(rng.normal(0.0, gnss_sigma_m)),
                "alt_noise": float(rng.normal(0.0, altitude_sigma_m)),
                "yaw_noise": float(rng.normal(0.0, yaw_sigma_deg)),
                "pitch_noise": float(rng.normal(0.0, pitch_sigma_deg)),
                "roll_noise": float(rng.normal(0.0, roll_sigma_deg)),
                "u_noise": float(rng.normal(0.0, pixel_sigma_px)),
                "v_noise": float(rng.normal(0.0, pixel_sigma_px)),
            }
        )

    def _eval_with_flags(
        use_gnss: bool,
        use_alt: bool,
        use_yaw: bool,
        use_pitch: bool,
        use_roll: bool,
        use_px: bool,
        ignore_distortion: bool = False,
    ) -> list[float]:
        eval_calib = (
            CameraCalibration(
                fx=calib.fx,
                fy=calib.fy,
                cx=calib.cx,
                cy=calib.cy,
                image_width=calib.image_width,
                image_height=calib.image_height,
                gimbal_mode=calib.gimbal_mode,
            )
            if ignore_distortion
            else calib
        )
        errs: list[float] = []
        for s in poses_and_targets:
            obs_lat, obs_lon = (
                _offset_latlon_meters(s["drone_lat"], s["drone_lon"], s["gnss_e_noise"], s["gnss_n_noise"])
                if use_gnss
                else (s["drone_lat"], s["drone_lon"])
            )
            obs_alt = max(1.0, s["alt_true"] + (s["alt_noise"] if use_alt else 0.0))
            obs_yaw = s["yaw_true"] + (s["yaw_noise"] if use_yaw else 0.0)
            obs_pitch = min(-5.0, s["pitch_true"] + (s["pitch_noise"] if use_pitch else 0.0))
            obs_roll = s["roll_true"] + (s["roll_noise"] if use_roll else 0.0)
            obs_u = s["u_true"] + (s["u_noise"] if use_px else 0.0)
            obs_v = s["v_true"] + (s["v_noise"] if use_px else 0.0)

            tel = {
                "latitude": obs_lat,
                "longitude": obs_lon,
                "altitude_m": obs_alt,
                "altitude_ref": "agl",
                "ground_elev_m": 0.0,
                "yaw_deg": obs_yaw,
                "pitch_deg": obs_pitch,
                "roll_deg": obs_roll,
                "gimbal_yaw_deg": obs_yaw,
                "gimbal_pitch_deg": obs_pitch,
                "gimbal_roll_deg": obs_roll,
                "gimbal_mode": "absolute_ned",
            }
            est = georeference_pixel(obs_u, obs_v, tel, eval_calib, allow_nadir_fallback=False)
            if est.latitude is not None and est.longitude is not None:
                errs.append(geodesic_distance_m(s["gt_lat"], s["gt_lon"], est.latitude, est.longitude))
        return errs

    noiseless_errors = _eval_with_flags(False, False, False, False, False, False)
    combined_errors = _eval_with_flags(True, True, True, True, True, True)
    summary = _error_summary(combined_errors)

    ablation_cases = [
        ("GNSS horizontal error", f"sigma={gnss_sigma_m} m", _eval_with_flags(True, False, False, False, False, False)),
        (
            "Altitude / terrain elevation error",
            f"sigma={altitude_sigma_m} m",
            _eval_with_flags(False, True, False, False, False, False),
        ),
        (
            "Yaw / heading error",
            f"sigma={yaw_sigma_deg} deg",
            _eval_with_flags(False, False, True, False, False, False),
        ),
        (
            "Gimbal pitch error",
            f"sigma={pitch_sigma_deg} deg",
            _eval_with_flags(False, False, False, True, False, False),
        ),
        ("Gimbal roll error", f"sigma={roll_sigma_deg} deg", _eval_with_flags(False, False, False, False, True, False)),
        (
            "Pixel bbox anchor error",
            f"sigma={pixel_sigma_px} px",
            _eval_with_flags(False, False, False, False, False, True),
        ),
        (
            "Uncorrected lens distortion (if ignored)",
            "k1=-0.045, k2=0.012",
            _eval_with_flags(False, False, False, False, False, False, ignore_distortion=True),
        ),
    ]

    dominant_sources = []
    for name, param, err_list in ablation_cases:
        s_stats = _error_summary(err_list)
        dominant_sources.append(
            {
                "source": name,
                "perturbation": param,
                "isolated_mean_error_m": s_stats["mean_error_m"],
                "isolated_p95_error_m": s_stats["p95_error_m"],
            }
        )
    dominant_sources.sort(key=lambda item: item["isolated_mean_error_m"], reverse=True)

    return {
        "run_type": "synthetic",
        "sample_count": len(combined_errors),
        **summary,
        "meets_10m_target": summary["mean_error_m"] <= 10.0,
        "target_scope_note": (
            f"Measured on {len(combined_errors)} synthetic UAV poses (AGL~{altitude_agl_m:.0f} m, "
            f"gimbal_pitch~{gimbal_pitch_deg:.0f} deg) with simulated sensor noise; "
            "validates math & error sensitivity on synthetic data only, not real-world field accuracy."
        ),
        "noise_config_json": {
            "seed": seed,
            "altitude_agl_m": altitude_agl_m,
            "gimbal_pitch_deg": gimbal_pitch_deg,
            "gnss_sigma_m": gnss_sigma_m,
            "altitude_sigma_m": altitude_sigma_m,
            "yaw_sigma_deg": yaw_sigma_deg,
            "pitch_sigma_deg": pitch_sigma_deg,
            "roll_sigma_deg": roll_sigma_deg,
            "pixel_sigma_px": pixel_sigma_px,
        },
        "dominant_error_sources_json": dominant_sources,
        "details_json": {
            "noiseless_roundtrip_max_error_m": round(max(noiseless_errors), 9) if noiseless_errors else None,
            "samples_evaluated": len(combined_errors),
            "histogram_bins_m": _build_histogram(combined_errors),
        },
    }


def _build_histogram(errors: list[float]) -> list[dict[str, Any]]:
    bins = [(0, 2), (2, 5), (5, 10), (10, 15), (15, 25), (25, 10000)]
    labels = ["0-2m", "2-5m", "5-10m", "10-15m", "15-25m", ">25m"]
    result = []
    for (lo, hi), label in zip(bins, labels, strict=True):
        count = sum(1 for e in errors if lo <= e < hi)
        result.append({"range": label, "count": count})
    return result


def evaluate_gcps(
    observations: list[dict[str, Any]],
    calib: CameraCalibration,
) -> dict[str, Any]:
    """Evaluate georeferencing positional error against real Ground Control Points (GCPs)."""
    errors: list[float] = []
    per_point: list[dict[str, Any]] = []
    ungeoreferenced = 0

    for obs in observations:
        tel = {
            "latitude": obs["drone_lat"],
            "longitude": obs["drone_lon"],
            "altitude_m": obs["drone_alt_agl_m"],
            "altitude_ref": "agl",
            "ground_elev_m": obs.get("true_elev_m", 0.0),
            "yaw_deg": obs["yaw_deg"],
            "pitch_deg": obs["pitch_deg"],
            "roll_deg": obs.get("roll_deg", 0.0),
            "gimbal_yaw_deg": obs["yaw_deg"] if obs.get("gimbal_mode", "absolute_ned") == "absolute_ned" else None,
            "gimbal_pitch_deg": obs["pitch_deg"] if obs.get("gimbal_mode", "absolute_ned") == "absolute_ned" else None,
            "gimbal_roll_deg": obs.get("roll_deg", 0.0)
            if obs.get("gimbal_mode", "absolute_ned") == "absolute_ned"
            else None,
            "gimbal_mode": obs.get("gimbal_mode", "absolute_ned"),
        }
        res = georeference_pixel(
            pixel_x=obs["pixel_x"],
            pixel_y=obs["pixel_y"],
            telemetry=tel,
            calib=calib,
            allow_nadir_fallback=False,
        )
        if res.latitude is None or res.longitude is None:
            ungeoreferenced += 1
            per_point.append(
                {
                    "label": obs["label"],
                    "status": res.status,
                    "error_m": None,
                    "note": res.note,
                }
            )
            continue

        err_m = geodesic_distance_m(obs["true_lat"], obs["true_lon"], res.latitude, res.longitude)
        errors.append(err_m)
        per_point.append(
            {
                "label": obs["label"],
                "status": res.status,
                "estimated_lat": round(res.latitude, 7),
                "estimated_lon": round(res.longitude, 7),
                "error_m": round(err_m, 4),
            }
        )

    if not errors:
        raise ValueError("No GCP observations produced valid ground intersections.")

    summary = _error_summary(errors)
    return {
        "run_type": "gcp",
        "sample_count": len(errors),
        **summary,
        "meets_10m_target": summary["mean_error_m"] <= 10.0,
        "target_scope_note": (
            f"Measured on {len(errors)} user-supplied GCP observations ({ungeoreferenced} ungeoreferenced)."
        ),
        "noise_config_json": {"source": "real_gcp_observations", "ungeoreferenced_count": ungeoreferenced},
        "dominant_error_sources_json": [],
        "details_json": {"per_point": per_point},
    }
