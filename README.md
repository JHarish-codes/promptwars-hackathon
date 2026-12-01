# MEETPU AI (மீட்பு AI)

**AI-Powered Disaster Assessment, UAV Georeferencing & Emergency Response Platform**  
*PromptWars x TechSpark — Current Milestone: Phases 1–3 Vertical Slice*

> [!IMPORTANT]
> **Technical Honesty Notice:** MEETPU AI strictly separates **AI detections**, **estimated locations**, **simulated/demo data**, and **human-confirmed emergencies**. A detected person is **not** a confirmed rescue case; human verification is required before dispatch.

---

## Architecture (Phases 1–3)

```text
+-------------------------------------------------------------------+
|  React + TypeScript + Tailwind Command Center (frontend/)         |
|  - Auth & Role Guard (Operator / Viewer)                          |
|  - Mission Manager & Validated Uploader (Video/Image/CSV/SRT/JSON)|
|  - Real-time DB Processing Stepper & Execution Logs               |
|  - Web Mercator Command Map + Live Synced Drone Cursor            |
|  - Original vs Annotated Video Player + GeoJSON/CSV Exports       |
|  - Synthetic & GCP Georeferencing Accuracy Evaluation Panel       |
+---------------------------------+---------------------------------+
                                  | REST + Signed Stream Tokens
                                  v
+-------------------------------------------------------------------+
|  FastAPI Backend (backend/app/)                                   |
|  - HMAC-SHA256 Bearer Tokens + Scoped Video Range Streaming       |
|  - SQLite + SQLAlchemy WAL Persistence (missions/files/jobs/dets) |
|  - Background Pipeline Worker Pool (ThreadPoolExecutor)           |
|    1. Frame Sampler + Near-Duplicate Skipper (grayscale MAD)      |
|    2. YOLO Detector (ONNX Runtime CPU/Edge or Ultralytics PyTorch)|
|    3. Constant-Velocity + Hungarian IoU Multi-Object Tracker      |
|    4. 3D Ray-Plane Georeferencing (Undistort->Cam->NED->ENU->pyproj)|
|    5. Annotated Video Copy Writer (VP8 WebM / H.264 / MP4)        |
+-------------------------------------------------------------------+
```

---

## Implemented Scope (Phases 1–3)

- **Phase 1 — Foundation:** Project structure, FastAPI + React/TypeScript skeleton, SQLite database, token authentication (`operator`/`viewer`), rate-limiting & security headers, mission CRUD, and strict upload validation (magic/OpenCV/Pillow verification, size limits, UUID storage, CSV/SRT telemetry validation, camera calibration JSON validation).
- **Phase 2 — Vision Slice:** Bounded background processing job runner with real stage states, frame sampling with near-duplicate skipping, real YOLO detection (`OnnxYoloDetector` & `UltralyticsYoloDetector`), persistent multi-object tracking (`MotionAwareIoUTracker`), and non-destructive annotated video generation with HTTP `206 Partial Content` streaming.
- **Phase 3 — Geospatial Slice:** CSV & DJI SRT telemetry ingestion + circular-yaw interpolation, exact 3D camera ray-plane georeferencing (`cv2.undistortPoints` -> gimbal/body NED rotation -> local ENU -> ECEF -> WGS84 via `pyproj`), explicit handling of missing metadata (`georeferenced` / `approximate` / `ungeoreferenced`), synthetic validation harness + GCP residual evaluator, interactive geospatial command map synced with video playback, and valid RFC 7946 GeoJSON + CSV exports.

*Phases 4–7 (flood segmentation, structural damage assessment, satellite SAR change detection, multi-agent triage, resource dispatch, and PDF reporting) are intentionally deferred until Phase 1–3 approval.*

---

## Quick Start (One Command)

```powershell
# 1. Copy example config (optional; defaults run cleanly in local dev)
copy .env.example .env

# 2. (When online) Download YOLOv8n weights & export ONNX edge model:
.\.venv\Scripts\python.exe backend\scripts\prepare_models.py

# 3. Start MEETPU AI (serves both API and compiled React UI at http://127.0.0.1:8000)
.\run.ps1
```

Optional dev mode (separate Vite HMR frontend on `:5173`):
```powershell
.\run.ps1 -DevFrontend
```

---

## Georeferencing Pipeline & Error Sources

For ground targets, pixels are sampled at the **bottom-center** of each 2D bounding box `((x1 + x2) / 2, y2)` because ground contact minimizes height-induced horizontal parallax relative to the bounding-box center.

1. Undistort pixel coordinates (`cv2.undistortPoints`) using Brown-Conrady `[k1, k2, p1, p2, k3]`.
2. Transform unit camera viewing ray through mounting/gimbal/body ZYX Tait-Bryan angles into NED and local ENU.
3. Intersect ray with local ground plane (`U = 0` at `alt_agl`) — rejecting rays above or grazing the horizon (`ungeoreferenced`).
4. Transform local ENU intersection via ECEF to WGS84 (`pyproj` `EPSG:4979`).

**Dominant Error Sources** (quantified via single-factor ablations in the Georef Accuracy tab):
1. **Gimbal pitch / drone attitude error** at oblique viewing angles (`tan/sec^2` range amplification).
2. **Altitude AGL / terrain elevation error** (scales radial ground offset linearly with `tan(off-nadir)`).
3. **GNSS horizontal error** (direct 1:1 translation bias).
4. **Yaw / heading drift** (rotates ground footprint proportional to slant range).
5. **Uncorrected radial lens distortion** near frame edges.

> **Scope of 10 m target:** The synthetic harness evaluates positional error only on simulated poses with modeled Gaussian sensor noise. Real-world accuracy depends on actual GNSS quality, gimbal calibration, and terrain relief (DEM).

---

## Dependency Justification

- **FastAPI / Uvicorn / Pydantic / SQLAlchemy**: Typed async web API, OpenAPI docs, background execution, SQLite persistence.
- **OpenCV (`opencv-python`) & Pillow**: Video decoding/encoding, frame diffing, `undistortPoints`/`projectPoints`, image validation.
- **Ultralytics + ONNX Runtime + ONNX**: Real YOLO object detection with CPU/GPU detection and lightweight ONNX edge inference (TensorRT export path for Jetson: `yolo export model=yolov8n.pt format=engine half=True` on Jetson Orin/Xavier).
- **pyproj & SciPy**: Exact WGS84 geodetic/ECEF/ENU transforms (`pyproj`) and Hungarian assignment (`linear_sum_assignment`) for tracking.
- **React / TypeScript / Tailwind CSS / Lucide**: Command-center SPA with custom Web Mercator map (works both online with Carto/OSM tiles and offline with tactical graticule).

---

## Known Limitations (Honest Assessment)

- **Standard COCO Weights Only (Phases 1–3):** Pretrained YOLOv8n detects `person`, `car`, `truck`, `bus`, `motorcycle`, `bicycle`, and `boat`. It does **not** detect `buildings`, `floodwater`, or `structural damage` (those belong to Phase 4).
- **Offline Weight Download:** If the environment has no internet access (`github.com` unreachable), `data/models/yolov8n.pt` must be supplied locally or `backend/scripts/prepare_models.py` run once online before triggering live YOLO inference.
- **Flat Local Ground Assumption:** Unless terrain elevation (`ground_elev_m`) is supplied in telemetry, georeferencing assumes a locally flat ground plane at the drone's AGL datum.
- **Sample Dataset (`DEMO MODE`):** `sample_data/demo_uav_flight.mp4` uses Ultralytics' bundled sample imagery (`bus.jpg`) paired with simulated Adyar, Chennai flight telemetry. Detections and coordinates are computed live, not hardcoded.
