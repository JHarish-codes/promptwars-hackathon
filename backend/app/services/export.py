"""Valid GeoJSON (RFC 7946) and CSV exporters for MEETPU AI detections."""

from __future__ import annotations

import csv
import io
from typing import Any

from app.db.models import Detection, Mission


def build_detections_geojson(
    mission: Mission,
    detections: list[Detection],
    include_approximate: bool = True,
) -> dict[str, Any]:
    """
    Build a valid RFC 7946 GeoJSON FeatureCollection containing ONLY detections
    with valid WGS84 coordinates (never emitting [0, 0] or fabricated coordinates).
    """
    features: list[dict[str, Any]] = []
    skipped_ungeoref = 0

    for det in detections:
        if det.latitude is None or det.longitude is None or det.georeferencing_status == "ungeoreferenced":
            skipped_ungeoref += 1
            continue
        if not include_approximate and det.georeferencing_status == "approximate":
            skipped_ungeoref += 1
            continue

        coords = [round(float(det.longitude), 7), round(float(det.latitude), 7)]
        if det.altitude_m is not None:
            coords.append(round(float(det.altitude_m), 3))

        features.append(
            {
                "type": "Feature",
                "id": det.id,
                "geometry": {
                    "type": "Point",
                    "coordinates": coords,
                },
                "properties": {
                    "mission_id": mission.id,
                    "mission_name": mission.name,
                    "is_demo": mission.is_demo,
                    "object_class": det.object_class,
                    "raw_model_class": det.raw_model_class,
                    "track_id": det.track_id,
                    "confidence": round(float(det.confidence), 4),
                    "bounding_box": [
                        round(float(det.bbox_x1), 2),
                        round(float(det.bbox_y1), 2),
                        round(float(det.bbox_x2), 2),
                        round(float(det.bbox_y2), 2),
                    ],
                    "pixel_anchor": [
                        round(float(det.pixel_anchor_x), 2),
                        round(float(det.pixel_anchor_y), 2),
                    ],
                    "latitude": round(float(det.latitude), 7),
                    "longitude": round(float(det.longitude), 7),
                    "timestamp_sec": round(float(det.timestamp_sec), 3),
                    "timestamp_utc": det.timestamp_utc,
                    "frame_index": det.frame_index,
                    "priority": "unassessed_phase5",
                    "damage_category": "unassessed_phase4",
                    "source": det.source,
                    "data_origin": det.data_origin,
                    "georeferencing_status": det.georeferencing_status,
                    "georeferencing_note": det.georeferencing_note,
                    "missing_metadata": det.missing_metadata_json,
                },
            }
        )

    return {
        "type": "FeatureCollection",
        "name": f"meetpu_{mission.id}_detections",
        "metadata": {
            "mission_id": mission.id,
            "mission_name": mission.name,
            "disaster_type": mission.disaster_type,
            "is_demo": mission.is_demo,
            "feature_count": len(features),
            "omitted_ungeoreferenced_count": skipped_ungeoref,
            "verification_notice": (
                "AI detections are NOT confirmed rescue cases. Human verification is required before dispatch."
            ),
        },
        "features": features,
    }


def build_detections_csv(mission: Mission, detections: list[Detection]) -> str:
    """Serialize all detection records (including ungeoreferenced status rows) to CSV."""
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "detection_id",
            "mission_id",
            "mission_name",
            "is_demo",
            "data_origin",
            "source",
            "track_id",
            "object_class",
            "raw_model_class",
            "confidence",
            "bbox_x1",
            "bbox_y1",
            "bbox_x2",
            "bbox_y2",
            "pixel_anchor_x",
            "pixel_anchor_y",
            "frame_index",
            "timestamp_sec",
            "timestamp_utc",
            "latitude",
            "longitude",
            "altitude_m",
            "slant_range_m",
            "georeferencing_status",
            "georeferencing_note",
            "missing_metadata",
            "drone_lat",
            "drone_lon",
            "drone_alt_m",
        ]
    )
    for det in detections:
        writer.writerow(
            [
                det.id,
                mission.id,
                mission.name,
                mission.is_demo,
                det.data_origin,
                det.source,
                det.track_id if det.track_id is not None else "",
                det.object_class,
                det.raw_model_class,
                round(float(det.confidence), 4),
                round(float(det.bbox_x1), 2),
                round(float(det.bbox_y1), 2),
                round(float(det.bbox_x2), 2),
                round(float(det.bbox_y2), 2),
                round(float(det.pixel_anchor_x), 2),
                round(float(det.pixel_anchor_y), 2),
                det.frame_index,
                round(float(det.timestamp_sec), 3),
                det.timestamp_utc or "",
                round(float(det.latitude), 7) if det.latitude is not None else "",
                round(float(det.longitude), 7) if det.longitude is not None else "",
                round(float(det.altitude_m), 3) if det.altitude_m is not None else "",
                round(float(det.slant_range_m), 2) if det.slant_range_m is not None else "",
                det.georeferencing_status,
                det.georeferencing_note or "",
                ";".join(det.missing_metadata_json or []),
                round(float(det.drone_lat), 7) if det.drone_lat is not None else "",
                round(float(det.drone_lon), 7) if det.drone_lon is not None else "",
                round(float(det.drone_alt_m), 2) if det.drone_alt_m is not None else "",
            ]
        )
    return output.getvalue()
