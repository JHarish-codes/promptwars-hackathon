export interface AuthConfig {
  demo_login_enabled: boolean;
  roles: string[];
}

export interface AuthSession {
  access_token: string;
  token_type: string;
  expires_in_seconds: number;
  username: string;
  role: "operator" | "viewer" | string;
}

export interface Mission {
  id: string;
  name: string;
  disaster_type: string;
  location_name: string;
  center_lat: number | null;
  center_lon: number | null;
  description: string;
  is_demo: boolean;
  status: string;
  created_by: string;
  created_at: string;
  updated_at: string;
  files_count: number;
  detections_count: number;
  unique_tracks_count: number;
  georeferenced_count: number;
}

export interface UploadedFile {
  id: string;
  mission_id: string;
  file_kind: "video" | "image" | "telemetry_csv" | "telemetry_srt" | "camera_calibration" | string;
  original_filename: string;
  mime_type: string;
  size_bytes: number;
  sha256: string;
  has_annotated: boolean;
  metadata_json: Record<string, unknown>;
  data_origin: string;
  created_at: string;
}

export interface TelemetryPoint {
  seq_index: number;
  timestamp_sec: number;
  timestamp_utc: string | null;
  latitude: number | null;
  longitude: number | null;
  altitude_m: number | null;
  altitude_ref: string;
  ground_elev_m: number;
  yaw_deg: number | null;
  pitch_deg: number | null;
  roll_deg: number | null;
  gimbal_yaw_deg: number | null;
  gimbal_pitch_deg: number | null;
  gimbal_roll_deg: number | null;
  gimbal_mode: string;
  source_format: string;
}

export interface JobLogEntry {
  timestamp: string;
  stage: string;
  message: string;
}

export interface ProcessingJob {
  id: string;
  mission_id: string;
  video_file_id: string | null;
  telemetry_file_id: string | null;
  calibration_file_id: string | null;
  status: "queued" | "running" | "completed" | "failed" | string;
  stage: string;
  total_frames: number;
  sampled_frames: number;
  skipped_duplicates: number;
  frames_processed: number;
  detections_count: number;
  unique_tracks_count: number;
  georeferenced_count: number;
  approximate_count: number;
  ungeoreferenced_count: number;
  vision_backend: string;
  inference_device: string;
  avg_inference_ms: number | null;
  error_message: string | null;
  logs_json: JobLogEntry[];
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface Detection {
  id: number;
  mission_id: string;
  job_id: string;
  file_id: string;
  track_id: number | null;
  object_class: string;
  raw_model_class: string;
  confidence: number;
  bbox_x1: number;
  bbox_y1: number;
  bbox_x2: number;
  bbox_y2: number;
  pixel_anchor_x: number;
  pixel_anchor_y: number;
  frame_index: number;
  timestamp_sec: number;
  timestamp_utc: string | null;
  image_width: number;
  image_height: number;
  latitude: number | null;
  longitude: number | null;
  altitude_m: number | null;
  slant_range_m: number | null;
  georeferencing_status: "georeferenced" | "approximate" | "ungeoreferenced" | string;
  georeferencing_note: string | null;
  missing_metadata_json: string[];
  drone_lat: number | null;
  drone_lon: number | null;
  drone_alt_m: number | null;
  source: string;
  data_origin: string;
  created_at: string;
}

export interface DetectionSummary {
  mission_id: string;
  is_demo: boolean;
  total_detections: number;
  unique_tracks: number;
  unique_people_tracks: number;
  by_class: Record<string, number>;
  unique_tracks_by_class: Record<string, number>;
  georef_status_counts: Record<string, number>;
  average_confidence: number | null;
}

export interface GeorefErrorSource {
  source: string;
  perturbation: string;
  isolated_mean_error_m: number;
  isolated_p95_error_m: number;
}

export interface GeorefValidationRun {
  id: string;
  mission_id: string | null;
  run_type: "synthetic" | "gcp" | string;
  sample_count: number;
  mean_error_m: number;
  median_error_m: number;
  p95_error_m: number;
  max_error_m: number;
  meets_10m_target: boolean;
  target_scope_note: string;
  noise_config_json: Record<string, unknown>;
  dominant_error_sources_json: GeorefErrorSource[];
  details_json: {
    noiseless_roundtrip_max_error_m?: number;
    histogram_bins_m?: Array<{ range: string; count: number }>;
    per_point?: Array<Record<string, unknown>>;
  };
  created_at: string;
}
