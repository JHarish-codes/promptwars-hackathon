"""Generate the compact DEMO MODE sample UAV dataset (video, CSV telemetry, SRT telemetry, camera calibration)."""

from __future__ import annotations

import csv
import json
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

import cv2
import numpy as np
import ultralytics


def _format_srt_ts(seconds: float) -> str:
    ms = int(round((seconds - int(seconds)) * 1000.0))
    total_s = int(seconds)
    if ms >= 1000:
        total_s += 1
        ms -= 1000
    h = total_s // 3600
    m = (total_s % 3600) // 60
    s = total_s % 60
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def main() -> None:
    out_dir = Path(__file__).resolve().parent
    out_dir.mkdir(parents=True, exist_ok=True)

    bus_path = Path(ultralytics.__file__).parent / "assets" / "bus.jpg"
    if not bus_path.exists():
        raise FileNotFoundError(f"Expected bundled sample image not found: {bus_path}")

    src_img = cv2.imread(str(bus_path))
    if src_img is None:
        raise RuntimeError("Failed to load Ultralytics bus.jpg")

    # Compose a wider 1600x900 canvas with muted coastal road/water margins around bus.jpg
    # so a 1280x720 UAV camera viewport can pan smoothly while keeping objects clearly visible.
    canvas_w, canvas_h = 1600, 960
    canvas = np.zeros((canvas_h, canvas_w, 3), dtype=np.uint8)
    # Dark slate-teal waterlogged ground background gradient
    y_grad = np.linspace(45, 72, canvas_h, dtype=np.uint8)[:, None, None]
    canvas[:, :, 0] = y_grad[:, :, 0] + 18
    canvas[:, :, 1] = y_grad[:, :, 0] + 10
    canvas[:, :, 2] = y_grad[:, :, 0] - 5

    # Resize bus.jpg to fit height 820 preserving aspect ratio
    scale = 820.0 / src_img.shape[0]
    new_w = int(round(src_img.shape[1] * scale))
    resized_src = cv2.resize(src_img, (new_w, 820), interpolation=cv2.INTER_AREA)

    x_off = (canvas_w - new_w) // 2
    y_off = (canvas_h - 820) // 2
    canvas[y_off : y_off + 820, x_off : x_off + new_w] = resized_src

    # Render 10-second 1280x720 @ 15 fps UAV pan video
    fps = 15.0
    duration_sec = 10.0
    total_frames = int(fps * duration_sec)
    vw, vh = 1280, 720
    video_path = out_dir / "demo_uav_flight.mp4"
    writer = cv2.VideoWriter(
        str(video_path),
        cv2.VideoWriter_fourcc(*"mp4v"),
        fps,
        (vw, vh),
    )
    if not writer.isOpened():
        raise RuntimeError("Could not open VideoWriter for sample_data/demo_uav_flight.mp4")

    try:
        for i in range(total_frames):
            t = i / float(max(1, total_frames - 1))
            # Smooth lateral + vertical UAV drift across canvas
            crop_x = int(round(40 + 240 * t))
            crop_y = int(round(120 + 70 * math.sin(math.pi * t)))
            frame = canvas[crop_y : crop_y + vh, crop_x : crop_x + vw].copy()
            writer.write(frame)
    finally:
        writer.release()

    # Generate matching 10 Hz simulated UAV flight telemetry over Adyar, Chennai
    start_dt = datetime(2026, 12, 1, 9, 30, 0, tzinfo=UTC)
    csv_path = out_dir / "demo_telemetry.csv"
    srt_path = out_dir / "demo_telemetry.srt"

    lat0 = 13.006800
    lon0 = 80.257000
    rows_csv: list[list[object]] = []
    srt_blocks: list[str] = []

    num_samples = 101  # 0.0s .. 10.0s at 0.1s step
    for idx in range(num_samples):
        ts = idx * 0.1
        utc_str = (start_dt + timedelta(seconds=ts)).isoformat().replace("+00:00", "Z")
        # UAV flies ~4.5 m/s NNE along flooded corridor
        north_m = 4.2 * ts
        east_m = 1.9 * ts
        lat = lat0 + (north_m / 111132.0)
        lon = lon0 + (east_m / (111320.0 * math.cos(math.radians(lat0))))
        alt_agl = 84.0 + 1.8 * math.sin(0.6 * ts)
        yaw = (24.0 + 2.5 * math.sin(0.4 * ts)) % 360.0
        pitch = -4.0 + 0.6 * math.cos(0.5 * ts)
        roll = 1.2 * math.sin(0.7 * ts)
        g_yaw = yaw
        g_pitch = -52.0 + 1.0 * math.sin(0.3 * ts)
        g_roll = 0.0

        rows_csv.append(
            [
                round(ts, 2),
                utc_str,
                round(lat, 7),
                round(lon, 7),
                round(alt_agl, 2),
                0.0,
                round(yaw, 2),
                round(pitch, 2),
                round(roll, 2),
                round(g_yaw, 2),
                round(g_pitch, 2),
                round(g_roll, 2),
                "absolute_ned",
            ]
        )

        t_start = _format_srt_ts(ts)
        t_end = _format_srt_ts(ts + 0.1)
        srt_blocks.append(
            "\n".join(
                [
                    str(idx + 1),
                    f"{t_start} --> {t_end}",
                    f"FrameCnt: {int(round(ts * fps))}, DiffTime: 100ms {utc_str}",
                    (
                        f"[latitude: {lat:.7f}] [longitude: {lon:.7f}] "
                        f"[rel_alt: {alt_agl:.2f} abs_alt: {alt_agl + 4.0:.2f}] "
                        f"[yaw: {yaw:.2f}] [pitch: {pitch:.2f}] [roll: {roll:.2f}] "
                        f"[gimbal_yaw: {g_yaw:.2f}] [gimbal_pitch: {g_pitch:.2f}] [gimbal_roll: {g_roll:.2f}]"
                    ),
                ]
            )
        )

    with csv_path.open("w", newline="", encoding="utf-8") as fp:
        w = csv.writer(fp)
        w.writerow(
            [
                "timestamp_sec",
                "timestamp_utc",
                "latitude",
                "longitude",
                "altitude_agl_m",
                "ground_elev_m",
                "yaw_deg",
                "pitch_deg",
                "roll_deg",
                "gimbal_yaw_deg",
                "gimbal_pitch_deg",
                "gimbal_roll_deg",
                "gimbal_mode",
            ]
        )
        w.writerows(rows_csv)

    srt_path.write_text("\n\n".join(srt_blocks) + "\n", encoding="utf-8")

    calib = {
        "fx": 1100.0,
        "fy": 1100.0,
        "cx": 640.0,
        "cy": 360.0,
        "image_width": 1280,
        "image_height": 720,
        "k1": -0.045,
        "k2": 0.012,
        "p1": 0.0004,
        "p2": -0.0003,
        "k3": 0.0,
        "gimbal_mode": "absolute_ned",
        "mounting_pitch_deg": -90.0,
        "mounting_yaw_deg": 0.0,
        "mounting_roll_deg": 0.0,
    }
    (out_dir / "demo_camera.json").write_text(json.dumps(calib, indent=2), encoding="utf-8")
    print(f"Generated DEMO dataset in {out_dir}")


if __name__ == "__main__":
    main()
