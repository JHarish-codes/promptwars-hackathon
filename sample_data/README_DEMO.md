# MEETPU AI Demo Dataset (`DEMO MODE`)

This directory contains a small sample dataset used solely for **DEMO MODE** verification and UI walkthroughs.

## Honest Provenance & Limitations
- **`demo_uav_flight.mp4`**: A 10-second `1280x720` @ 15 fps panning clip generated locally by `generate_sample.py` over Ultralytics' bundled public sample street image (`bus.jpg`).
- **`demo_telemetry.csv` & `demo_telemetry.srt`**: **Simulated** UAV GNSS flight track and stabilized gimbal orientation over Adyar Estuary, Chennai (`13.0068, 80.2570`) — NOT real flight logs captured over that imagery.
- **`demo_camera.json`**: Simulated pinhole + Brown-Conrady camera calibration matching `1280x720`.

## What Is Real in Demo Mode
When you launch Demo Mode in MEETPU AI, **no detections or coordinates are hardcoded**:
1. The real YOLOv8n / ONNX detector runs live inference on sampled frames.
2. `MotionAwareIoUTracker` assigns persistent tracking IDs across frames.
3. The 3D `pyproj` ENU/ECEF ray-plane georeferencing engine computes coordinates from the simulated telemetry and camera intrinsics.
4. Outputs in the UI, GeoJSON, and CSV are explicitly tagged `is_demo: true` and `data_origin: "demo_mode_real_model_output"`.
