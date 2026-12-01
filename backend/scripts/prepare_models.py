"""Download YOLOv8n weights, export to ONNX edge format, and benchmark CPU inference."""

from __future__ import annotations

import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import get_settings  # noqa: E402
from app.services.vision import (  # noqa: E402
    OnnxYoloDetector,
    UltralyticsYoloDetector,
    benchmark_detector,
    detect_compute_device,
    export_yolo_to_onnx,
)


def main() -> None:
    settings = get_settings()
    os.environ.setdefault("YOLO_CONFIG_DIR", str(settings.models_dir / ".ultralytics"))
    settings.models_dir.mkdir(parents=True, exist_ok=True)

    pt_target = settings.models_dir / settings.yolo_model_name
    device = detect_compute_device(settings.vision_device)

    print(f"Preparing YOLO model ({settings.yolo_model_name}) on device={device}...")
    from ultralytics import YOLO

    if not pt_target.exists():
        # Ultralytics downloads into cwd or cache; load and save to models_dir cleanly
        prev_cwd = Path.cwd()
        os.chdir(settings.models_dir)
        try:
            model = YOLO(settings.yolo_model_name)
        finally:
            os.chdir(prev_cwd)
        if not pt_target.exists() and hasattr(model, "ckpt_path") and model.ckpt_path:
            ckpt = Path(model.ckpt_path)
            if ckpt.exists():
                pt_target.write_bytes(ckpt.read_bytes())

    print(f"PyTorch weights ready: {pt_target} ({pt_target.stat().st_size / 1e6:.2f} MB)")

    onnx_target = settings.yolo_onnx_path
    if not onnx_target.exists():
        export_yolo_to_onnx(pt_target, onnx_target, imgsz=settings.vision_imgsz)
    print(f"ONNX edge model ready: {onnx_target} ({onnx_target.stat().st_size / 1e6:.2f} MB)")

    # Quick sanity check on Ultralytics bus.jpg
    import cv2
    import ultralytics

    bus_img = Path(ultralytics.__file__).parent / "assets" / "bus.jpg"
    if bus_img.exists():
        frame = cv2.imread(str(bus_img))
        pt_det = UltralyticsYoloDetector(pt_target, imgsz=settings.vision_imgsz, device=device)
        onnx_det = OnnxYoloDetector(onnx_target, imgsz=settings.vision_imgsz, device=device)
        r_pt = pt_det.detect(frame, conf_threshold=0.28, iou_threshold=0.45)
        r_onnx = onnx_det.detect(frame, conf_threshold=0.28, iou_threshold=0.45)
        print(f"Sanity check on bus.jpg -> PyTorch detections: {len(r_pt)}, ONNX detections: {len(r_onnx)}")

        b_pt = benchmark_detector(pt_det, iterations=8)
        b_onnx = benchmark_detector(onnx_det, iterations=8)
        print(f"Benchmark PyTorch: {b_pt.mean_latency_ms} ms/frame ({b_pt.fps} FPS)")
        print(f"Benchmark ONNX:    {b_onnx.mean_latency_ms} ms/frame ({b_onnx.fps} FPS)")


if __name__ == "__main__":
    main()
