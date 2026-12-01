"""AI Vision detection (YOLO / ONNX Runtime), near-duplicate frame sampling, tracking, and annotated video rendering."""

from __future__ import annotations

import logging
import math
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment

from app.core.config import Settings

logger = logging.getLogger(__name__)

# COCO 80-class indices relevant to disaster assessment & rescue response.
# Note: Standard COCO models do NOT include 'building' or 'flood_damage';
# those require specialized models (addressed in Phase 4).
DISASTER_COCO_CLASSES: dict[int, str] = {
    0: "person",
    1: "bicycle",
    2: "car",
    3: "motorcycle",
    5: "bus",
    7: "truck",
    8: "boat",
}

CLASS_COLORS_BGR: dict[str, tuple[int, int, int]] = {
    "person": (36, 160, 255),  # High-contrast amber-orange
    "boat": (150, 220, 40),  # Emerald-teal
    "car": (245, 190, 50),  # Cyan-blue
    "truck": (235, 140, 60),
    "bus": (210, 120, 230),
    "motorcycle": (200, 220, 90),
    "bicycle": (180, 200, 120),
}


@dataclass
class RawDetection:
    object_class: str
    raw_model_class: str
    confidence: float
    bbox_x1: float
    bbox_y1: float
    bbox_x2: float
    bbox_y2: float


@dataclass
class TrackedDetection(RawDetection):
    track_id: int


class ObjectDetector(Protocol):
    backend_name: str
    device_name: str
    source_label: str

    def detect(self, frame_bgr: np.ndarray, conf_threshold: float, iou_threshold: float) -> list[RawDetection]: ...


def detect_compute_device(requested: str = "auto") -> str:
    """Detect CUDA GPU if available, otherwise return cpu."""
    if requested in {"cpu", "cuda"}:
        return requested
    try:
        import torch

        if torch.cuda.is_available():
            return "cuda"
    except Exception as exc:
        logger.debug("CUDA availability check skipped/failed, using CPU: %s", exc)
    return "cpu"


def _letterbox(
    image: np.ndarray,
    new_shape: int = 640,
    color: tuple[int, int, int] = (114, 114, 114),
) -> tuple[np.ndarray, float, tuple[float, float]]:
    h, w = image.shape[:2]
    scale = min(new_shape / h, new_shape / w)
    new_unpad = (int(round(w * scale)), int(round(h * scale)))
    dw = (new_shape - new_unpad[0]) / 2.0
    dh = (new_shape - new_unpad[1]) / 2.0

    resized = cv2.resize(image, new_unpad, interpolation=cv2.INTER_LINEAR) if (w, h) != new_unpad else image
    top, bottom = int(round(dh - 0.1)), int(round(dh + 0.1))
    left, right = int(round(dw - 0.1)), int(round(dw + 0.1))
    padded = cv2.copyMakeBorder(resized, top, bottom, left, right, cv2.BORDER_CONSTANT, value=color)
    return padded, scale, (dw, dh)


class OnnxYoloDetector:
    """Edge-optimized YOLOv8 ONNX Runtime detector (no PyTorch runtime needed at inference)."""

    def __init__(self, onnx_path: Path, imgsz: int = 640, device: str = "cpu") -> None:
        import onnxruntime as ort

        providers = ["CPUExecutionProvider"]
        if device == "cuda" and "CUDAExecutionProvider" in ort.get_available_providers():
            providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
        self.session = ort.InferenceSession(str(onnx_path), providers=providers)
        self.input_name = self.session.get_inputs()[0].name
        self.imgsz = imgsz
        self.backend_name = "onnxruntime"
        self.device_name = "cuda" if providers[0] == "CUDAExecutionProvider" else "cpu"
        self.source_label = f"uav_{onnx_path.stem}_onnx"

    def detect(
        self,
        frame_bgr: np.ndarray,
        conf_threshold: float = 0.28,
        iou_threshold: float = 0.45,
    ) -> list[RawDetection]:
        orig_h, orig_w = frame_bgr.shape[:2]
        padded, scale, (pad_w, pad_h) = _letterbox(frame_bgr, new_shape=self.imgsz)
        rgb = cv2.cvtColor(padded, cv2.COLOR_BGR2RGB)
        blob = np.transpose(rgb.astype(np.float32) / 255.0, (2, 0, 1))[None, ...]

        outputs = self.session.run(None, {self.input_name: blob})
        preds = outputs[0]
        if preds.ndim == 3:
            preds = preds[0]
        # YOLOv8 ONNX shape is (4 + num_classes, N) -> transpose to (N, 4 + num_classes)
        if preds.shape[0] < preds.shape[1]:
            preds = preds.T

        boxes_xywh = preds[:, :4]
        class_scores = preds[:, 4:]
        class_ids = np.argmax(class_scores, axis=1)
        confidences = class_scores[np.arange(len(class_scores)), class_ids]

        mask = confidences >= conf_threshold
        boxes_xywh = boxes_xywh[mask]
        class_ids = class_ids[mask]
        confidences = confidences[mask]

        if len(boxes_xywh) == 0:
            return []

        nms_boxes: list[list[float]] = []
        valid_indices: list[int] = []
        for idx, (cx, cy, bw, bh) in enumerate(boxes_xywh):
            cls_id = int(class_ids[idx])
            if cls_id not in DISASTER_COCO_CLASSES:
                continue
            x1 = (cx - bw / 2.0 - pad_w) / scale
            y1 = (cy - bh / 2.0 - pad_h) / scale
            w = bw / scale
            h = bh / scale
            nms_boxes.append([float(x1), float(y1), float(w), float(h)])
            valid_indices.append(idx)

        if not nms_boxes:
            return []

        valid_scores = [float(confidences[i]) for i in valid_indices]
        keep = cv2.dnn.NMSBoxes(nms_boxes, valid_scores, conf_threshold, iou_threshold)
        if len(keep) == 0:
            return []

        detections: list[RawDetection] = []
        for k in np.array(keep).flatten().tolist():
            orig_idx = valid_indices[k]
            cls_id = int(class_ids[orig_idx])
            label = DISASTER_COCO_CLASSES[cls_id]
            x1, y1, w, h = nms_boxes[k]
            x1_c = max(0.0, min(float(orig_w), x1))
            y1_c = max(0.0, min(float(orig_h), y1))
            x2_c = max(0.0, min(float(orig_w), x1 + w))
            y2_c = max(0.0, min(float(orig_h), y1 + h))
            if x2_c <= x1_c or y2_c <= y1_c:
                continue
            detections.append(
                RawDetection(
                    object_class=label,
                    raw_model_class=label,
                    confidence=round(valid_scores[k], 4),
                    bbox_x1=round(x1_c, 2),
                    bbox_y1=round(y1_c, 2),
                    bbox_x2=round(x2_c, 2),
                    bbox_y2=round(y2_c, 2),
                )
            )
        return detections


class UltralyticsYoloDetector:
    """Ultralytics YOLO detector with automatic hardware device selection."""

    def __init__(self, model_path: str | Path, imgsz: int = 640, device: str = "cpu") -> None:
        from ultralytics import YOLO

        self.model = YOLO(str(model_path))
        self.imgsz = imgsz
        self.device_name = device
        self.backend_name = "ultralytics"
        self.source_label = f"uav_{Path(model_path).stem}"

    def detect(
        self,
        frame_bgr: np.ndarray,
        conf_threshold: float = 0.28,
        iou_threshold: float = 0.45,
    ) -> list[RawDetection]:
        results = self.model.predict(
            source=frame_bgr,
            conf=conf_threshold,
            iou=iou_threshold,
            imgsz=self.imgsz,
            device=self.device_name,
            verbose=False,
        )
        detections: list[RawDetection] = []
        if not results:
            return detections
        res = results[0]
        if res.boxes is None:
            return detections
        names = res.names or {}
        for box in res.boxes:
            cls_id = int(box.cls[0].item())
            if cls_id not in DISASTER_COCO_CLASSES:
                continue
            label = DISASTER_COCO_CLASSES[cls_id]
            raw_name = str(names.get(cls_id, label))
            x1, y1, x2, y2 = [float(v) for v in box.xyxy[0].tolist()]
            conf = float(box.conf[0].item())
            detections.append(
                RawDetection(
                    object_class=label,
                    raw_model_class=raw_name,
                    confidence=round(conf, 4),
                    bbox_x1=round(x1, 2),
                    bbox_y1=round(y1, 2),
                    bbox_x2=round(x2, 2),
                    bbox_y2=round(y2, 2),
                )
            )
        return detections


def build_detector(settings: Settings, preferred_backend: str = "auto") -> ObjectDetector:
    """Instantiate ONNX or Ultralytics YOLO detector based on config and availability."""
    os.environ.setdefault("YOLO_CONFIG_DIR", str(settings.models_dir / ".ultralytics"))
    device = detect_compute_device(settings.vision_device)
    backend = preferred_backend if preferred_backend != "auto" else settings.vision_backend

    onnx_path = settings.yolo_onnx_path
    pt_path = settings.models_dir / settings.yolo_model_name

    if backend in {"auto", "onnx"} and onnx_path.exists():
        return OnnxYoloDetector(onnx_path=onnx_path, imgsz=settings.vision_imgsz, device=device)

    model_source: str | Path = pt_path if pt_path.exists() else settings.yolo_model_name
    if not pt_path.exists() and not onnx_path.exists():
        logger.warning(
            "YOLO weights not found locally at %s or %s; Ultralytics will attempt download.",
            pt_path,
            onnx_path,
        )
    if backend == "onnx" and not onnx_path.exists():
        logger.info("ONNX weights not found at %s; attempting export via Ultralytics.", onnx_path)
        exported = export_yolo_to_onnx(model_source, onnx_path, imgsz=settings.vision_imgsz)
        return OnnxYoloDetector(onnx_path=exported, imgsz=settings.vision_imgsz, device=device)

    try:
        return UltralyticsYoloDetector(model_path=model_source, imgsz=settings.vision_imgsz, device=device)
    except Exception as exc:
        raise RuntimeError(
            f"Could not load YOLO detector ({model_source}). If offline, place '{settings.yolo_model_name}' "
            f"or '{onnx_path.name}' in '{settings.models_dir}' or run backend/scripts/prepare_models.py when online. "
            f"Underlying error: {exc}"
        ) from exc


def export_yolo_to_onnx(
    model_source: str | Path,
    target_onnx_path: Path,
    imgsz: int = 640,
) -> Path:
    """Export Ultralytics YOLO weights to ONNX for edge deployment."""
    from ultralytics import YOLO

    target_onnx_path.parent.mkdir(parents=True, exist_ok=True)
    model = YOLO(str(model_source))
    exported = Path(model.export(format="onnx", imgsz=imgsz, simplify=False))
    if exported.resolve() != target_onnx_path.resolve():
        target_onnx_path.write_bytes(exported.read_bytes())
    return target_onnx_path


@dataclass
class _TrackState:
    track_id: int
    object_class: str
    bbox: tuple[float, float, float, float]
    vx: float = 0.0
    vy: float = 0.0
    age_missed: int = 0

    def predicted_bbox(self) -> tuple[float, float, float, float]:
        x1, y1, x2, y2 = self.bbox
        return (x1 + self.vx, y1 + self.vy, x2 + self.vx, y2 + self.vy)


def _bbox_iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ix1 = max(a[0], b[0])
    iy1 = max(a[1], b[1])
    ix2 = min(a[2], b[2])
    iy2 = min(a[3], b[3])
    iw = max(0.0, ix2 - ix1)
    ih = max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    area_a = max(1e-6, (a[2] - a[0]) * (a[3] - a[1]))
    area_b = max(1e-6, (b[2] - b[0]) * (b[3] - b[1]))
    return inter / (area_a + area_b - inter)


class MotionAwareIoUTracker:
    """Deterministic multi-object tracker using constant-velocity prediction + Hungarian assignment."""

    def __init__(self, iou_threshold: float = 0.18, max_missed: int = 4, max_center_shift_ratio: float = 1.6) -> None:
        self.iou_threshold = iou_threshold
        self.max_missed = max_missed
        self.max_center_shift_ratio = max_center_shift_ratio
        self._next_id = 1
        self._tracks: list[_TrackState] = []

    @property
    def unique_tracks_count(self) -> int:
        return self._next_id - 1

    def update(self, detections: list[RawDetection]) -> list[TrackedDetection]:
        if not detections:
            for tr in self._tracks:
                tr.age_missed += 1
            self._tracks = [tr for tr in self._tracks if tr.age_missed <= self.max_missed]
            return []

        if not self._tracks:
            out: list[TrackedDetection] = []
            for det in detections:
                tid = self._next_id
                self._next_id += 1
                self._tracks.append(
                    _TrackState(
                        track_id=tid,
                        object_class=det.object_class,
                        bbox=(det.bbox_x1, det.bbox_y1, det.bbox_x2, det.bbox_y2),
                    )
                )
                out.append(self._to_tracked(det, tid))
            return out

        num_t = len(self._tracks)
        num_d = len(detections)
        cost = np.full((num_t, num_d), 1e6, dtype=np.float64)

        for ti, tr in enumerate(self._tracks):
            pred = tr.predicted_bbox()
            pw = max(12.0, pred[2] - pred[0])
            ph = max(12.0, pred[3] - pred[1])
            pcx, pcy = (pred[0] + pred[2]) / 2.0, (pred[1] + pred[3]) / 2.0
            diag = math.hypot(pw, ph)

            for di, det in enumerate(detections):
                if det.object_class != tr.object_class:
                    continue
                d_box = (det.bbox_x1, det.bbox_y1, det.bbox_x2, det.bbox_y2)
                iou = _bbox_iou(pred, d_box)
                dcx, dcy = (d_box[0] + d_box[2]) / 2.0, (d_box[1] + d_box[3]) / 2.0
                dist_norm = math.hypot(dcx - pcx, dcy - pcy) / diag
                if iou >= self.iou_threshold or dist_norm <= self.max_center_shift_ratio:
                    cost[ti, di] = (1.0 - iou) + 0.25 * dist_norm

        row_ind, col_ind = linear_sum_assignment(cost)
        matched_tracks: set[int] = set()
        matched_dets: set[int] = set()
        det_to_track: dict[int, int] = {}

        for ti, di in zip(row_ind.tolist(), col_ind.tolist(), strict=True):
            if cost[ti, di] >= 1e5:
                continue
            matched_tracks.add(ti)
            matched_dets.add(di)
            tr = self._tracks[ti]
            det = detections[di]
            new_box = (det.bbox_x1, det.bbox_y1, det.bbox_x2, det.bbox_y2)
            old_cx = (tr.bbox[0] + tr.bbox[2]) / 2.0
            old_cy = (tr.bbox[1] + tr.bbox[3]) / 2.0
            new_cx = (new_box[0] + new_box[2]) / 2.0
            new_cy = (new_box[1] + new_box[3]) / 2.0
            tr.vx = 0.6 * (new_cx - old_cx) + 0.4 * tr.vx
            tr.vy = 0.6 * (new_cy - old_cy) + 0.4 * tr.vy
            tr.bbox = new_box
            tr.age_missed = 0
            det_to_track[di] = tr.track_id

        for ti, tr in enumerate(self._tracks):
            if ti not in matched_tracks:
                tr.age_missed += 1

        self._tracks = [tr for tr in self._tracks if tr.age_missed <= self.max_missed]

        for di, det in enumerate(detections):
            if di not in matched_dets:
                tid = self._next_id
                self._next_id += 1
                self._tracks.append(
                    _TrackState(
                        track_id=tid,
                        object_class=det.object_class,
                        bbox=(det.bbox_x1, det.bbox_y1, det.bbox_x2, det.bbox_y2),
                    )
                )
                det_to_track[di] = tid

        return [self._to_tracked(det, det_to_track[di]) for di, det in enumerate(detections)]

    @staticmethod
    def _to_tracked(det: RawDetection, track_id: int) -> TrackedDetection:
        return TrackedDetection(
            track_id=track_id,
            object_class=det.object_class,
            raw_model_class=det.raw_model_class,
            confidence=det.confidence,
            bbox_x1=det.bbox_x1,
            bbox_y1=det.bbox_y1,
            bbox_x2=det.bbox_x2,
            bbox_y2=det.bbox_y2,
        )


def is_near_duplicate_frame(
    prev_thumb_gray: np.ndarray | None,
    curr_frame_bgr: np.ndarray,
    mad_threshold: float,
) -> tuple[bool, np.ndarray]:
    """Check whether current frame is nearly identical to previous analyzed frame."""
    small = cv2.resize(curr_frame_bgr, (96, 54), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    if prev_thumb_gray is None:
        return False, gray
    mad = float(np.mean(np.abs(gray.astype(np.float32) - prev_thumb_gray.astype(np.float32))))
    return mad < mad_threshold, gray


def open_browser_playable_writer(
    base_output_no_ext: Path,
    fps: float,
    width: int,
    height: int,
) -> tuple[cv2.VideoWriter, Path, str]:
    """
    Open an OpenCV VideoWriter choosing a browser-compatible codec when available.
    Tries WebM VP8/VP9 first (plays natively in Chrome/Edge/Firefox without external ffmpeg),
    then H.264/avc1 MP4, and finally mp4v MP4 fallback.
    """
    candidates = [
        (".webm", "VP80", "video/webm"),
        (".webm", "VP90", "video/webm"),
        (".mp4", "avc1", "video/mp4"),
        (".mp4", "H264", "video/mp4"),
        (".mp4", "mp4v", "video/mp4"),
    ]
    safe_fps = max(1.0, float(fps))
    for ext, fourcc_str, mime in candidates:
        out_path = base_output_no_ext.with_suffix(ext)
        fourcc = cv2.VideoWriter_fourcc(*fourcc_str)
        writer = cv2.VideoWriter(str(out_path), fourcc, safe_fps, (width, height))
        if writer.isOpened():
            logger.info("Opened annotated video writer: %s (fourcc=%s)", out_path.name, fourcc_str)
            return writer, out_path, mime
        writer.release()
        if out_path.exists():
            out_path.unlink(missing_ok=True)
    raise RuntimeError("No working OpenCV VideoWriter codec found on this system.")


def draw_frame_annotations(
    frame_bgr: np.ndarray,
    frame_idx: int,
    timestamp_sec: float,
    annotations: list[dict[str, Any]],
    telemetry: dict[str, Any] | None,
    unique_tracks_so_far: int,
    is_demo: bool = False,
) -> np.ndarray:
    """Draw clean command-center detection overlays without modifying the source buffer."""
    canvas = frame_bgr.copy()
    h, w = canvas.shape[:2]

    # Top telemetry & detection HUD strip
    overlay = canvas.copy()
    cv2.rectangle(overlay, (0, 0), (w, 34), (15, 23, 42), -1)
    cv2.addWeighted(overlay, 0.78, canvas, 0.22, 0, canvas)

    if telemetry and telemetry.get("latitude") is not None and telemetry.get("longitude") is not None:
        alt_txt = f"{telemetry['altitude_m']:.1f}m" if telemetry.get("altitude_m") is not None else "no-alt"
        tel_str = f"GPS {telemetry['latitude']:.5f}, {telemetry['longitude']:.5f} | ALT {alt_txt}"
    else:
        tel_str = "NO TELEMETRY"

    prefix = "DEMO MODE | " if is_demo else ""
    hud = f"{prefix}MEETPU AI | F:{frame_idx} | t={timestamp_sec:.2f}s | Tracks:{unique_tracks_so_far} | {tel_str}"
    cv2.putText(canvas, hud, (10, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (226, 232, 240), 1, cv2.LINE_AA)

    for ann in annotations:
        x1 = int(round(ann["bbox_x1"]))
        y1 = int(round(ann["bbox_y1"]))
        x2 = int(round(ann["bbox_x2"]))
        y2 = int(round(ann["bbox_y2"]))
        cls_name = ann["object_class"]
        color = CLASS_COLORS_BGR.get(cls_name, (56, 189, 248))

        cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 2)
        # Ground-contact anchor (bottom-center of bbox)
        ax = int(round(ann["pixel_anchor_x"]))
        ay = int(round(ann["pixel_anchor_y"]))
        cv2.circle(canvas, (ax, ay), 4, (255, 255, 255), -1)
        cv2.circle(canvas, (ax, ay), 3, color, -1)

        tid = ann.get("track_id")
        id_prefix = f"#{tid} " if tid is not None else ""
        label = f"{id_prefix}{cls_name} {ann['confidence']:.2f}"
        if ann.get("latitude") is not None and ann.get("longitude") is not None:
            tag = "~" if ann.get("georeferencing_status") == "approximate" else ""
            label += f" ({tag}{ann['latitude']:.4f},{ann['longitude']:.4f})"
        else:
            label += " [ungeoref]"

        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.45, 1)
        ly = max(36 + th + 6, y1)
        cv2.rectangle(canvas, (x1, ly - th - 6), (min(w, x1 + tw + 8), ly), color, -1)
        cv2.putText(canvas, label, (x1 + 4, ly - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (15, 23, 42), 1, cv2.LINE_AA)

    return canvas


@dataclass
class EdgeBenchmarkResult:
    backend: str
    device: str
    imgsz: int
    iterations: int
    mean_latency_ms: float
    p95_latency_ms: float
    fps: float


def benchmark_detector(
    detector: ObjectDetector,
    width: int = 1280,
    height: int = 720,
    iterations: int = 15,
) -> EdgeBenchmarkResult:
    """Measure real detector inference latency and throughput on synthetic frames."""
    dummy = np.zeros((height, width, 3), dtype=np.uint8)
    # Warmup
    detector.detect(dummy, conf_threshold=0.3, iou_threshold=0.45)

    timings_ms: list[float] = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        detector.detect(dummy, conf_threshold=0.3, iou_threshold=0.45)
        timings_ms.append((time.perf_counter() - t0) * 1000.0)

    mean_ms = float(np.mean(timings_ms))
    p95_ms = float(np.percentile(timings_ms, 95))
    fps = 1000.0 / mean_ms if mean_ms > 0 else 0.0
    return EdgeBenchmarkResult(
        backend=detector.backend_name,
        device=detector.device_name,
        imgsz=getattr(detector, "imgsz", 640),
        iterations=iterations,
        mean_latency_ms=round(mean_ms, 2),
        p95_latency_ms=round(p95_ms, 2),
        fps=round(fps, 2),
    )
