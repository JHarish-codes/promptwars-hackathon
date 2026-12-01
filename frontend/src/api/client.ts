import type {
  AuthConfig,
  AuthSession,
  Detection,
  DetectionSummary,
  GeorefValidationRun,
  Mission,
  ProcessingJob,
  TelemetryPoint,
  UploadedFile,
} from "../types";

const TOKEN_KEY = "meetpu_auth_session";

export function loadStoredSession(): AuthSession | null {
  try {
    const raw = localStorage.getItem(TOKEN_KEY);
    return raw ? (JSON.parse(raw) as AuthSession) : null;
  } catch {
    return null;
  }
}

export function saveStoredSession(session: AuthSession | null): void {
  if (!session) {
    localStorage.removeItem(TOKEN_KEY);
    return;
  }
  localStorage.setItem(TOKEN_KEY, JSON.stringify(session));
}

class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null
): Promise<T> {
  const headers = new Headers(options.headers);
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const resp = await fetch(path, { ...options, headers });
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const data = await resp.json();
      detail = data.detail || detail;
    } catch {
      detail = (await resp.text()) || detail;
    }
    throw new ApiError(resp.status, detail);
  }
  if (resp.status === 204) {
    return undefined as T;
  }
  return (await resp.json()) as T;
}

export const api = {
  getAuthConfig: () => request<AuthConfig>("/api/v1/auth/config"),
  login: (username: string, password: string) =>
    request<AuthSession>("/api/v1/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  demoLogin: () =>
    request<AuthSession>("/api/v1/auth/demo-login", {
      method: "POST",
    }),
  me: (token: string) => request<{ username: string; role: string }>("/api/v1/auth/me", {}, token),

  listMissions: (token: string) => request<Mission[]>("/api/v1/missions", {}, token),
  createMission: (
    token: string,
    payload: {
      name: string;
      disaster_type: string;
      location_name: string;
      center_lat?: number | null;
      center_lon?: number | null;
      description?: string;
    }
  ) =>
    request<Mission>(
      "/api/v1/missions",
      { method: "POST", body: JSON.stringify(payload) },
      token
    ),
  launchDemoMission: (token: string) =>
    request<{ mission: Mission; job: ProcessingJob }>(
      "/api/v1/missions/demo",
      { method: "POST" },
      token
    ),
  deleteMission: (token: string, missionId: string) =>
    request<void>(`/api/v1/missions/${missionId}`, { method: "DELETE" }, token),

  listFiles: (token: string, missionId: string) =>
    request<UploadedFile[]>(`/api/v1/missions/${missionId}/files`, {}, token),
  uploadFile: (
    token: string,
    missionId: string,
    kind: "video" | "image" | "telemetry" | "camera_calibration",
    file: File
  ) => {
    const form = new FormData();
    form.append("file", file);
    return request<UploadedFile>(
      `/api/v1/missions/${missionId}/uploads/${kind}`,
      { method: "POST", body: form },
      token
    );
  },

  getTelemetry: (token: string, missionId: string) =>
    request<TelemetryPoint[]>(`/api/v1/missions/${missionId}/telemetry`, {}, token),

  startJob: (
    token: string,
    missionId: string,
    payload: {
      video_file_id?: string | null;
      telemetry_file_id?: string | null;
      calibration_file_id?: string | null;
      sample_fps: number;
      conf_threshold: number;
      allow_nadir_fallback: boolean;
      preferred_backend: string;
    }
  ) =>
    request<ProcessingJob>(
      `/api/v1/missions/${missionId}/jobs`,
      { method: "POST", body: JSON.stringify(payload) },
      token
    ),
  listJobs: (token: string, missionId: string) =>
    request<ProcessingJob[]>(`/api/v1/missions/${missionId}/jobs`, {}, token),
  getJob: (token: string, jobId: string) =>
    request<ProcessingJob>(`/api/v1/jobs/${jobId}`, {}, token),

  listDetections: (token: string, missionId: string) =>
    request<Detection[]>(`/api/v1/missions/${missionId}/detections`, {}, token),
  getDetectionSummary: (token: string, missionId: string) =>
    request<DetectionSummary>(`/api/v1/missions/${missionId}/detections/summary`, {}, token),

  getStreamToken: (token: string, fileId: string, kind: "original" | "annotated") =>
    request<{ stream_token: string; stream_url: string; expires_in_seconds: number }>(
      `/api/v1/uploads/${fileId}/stream-token?kind=${kind}`,
      {},
      token
    ),

  runSyntheticValidation: (
    token: string,
    payload: {
      mission_id?: string | null;
      sample_count: number;
      seed: number;
      altitude_agl_m: number;
      gimbal_pitch_deg: number;
      gnss_sigma_m: number;
      altitude_sigma_m: number;
      yaw_sigma_deg: number;
      pitch_sigma_deg: number;
      roll_sigma_deg: number;
      pixel_sigma_px: number;
    }
  ) =>
    request<GeorefValidationRun>(
      "/api/v1/georef/validate/synthetic",
      { method: "POST", body: JSON.stringify(payload) },
      token
    ),
  listValidations: (token: string, missionId?: string | null) =>
    request<GeorefValidationRun[]>(
      missionId ? `/api/v1/georef/validations?mission_id=${missionId}` : "/api/v1/georef/validations",
      {},
      token
    ),

  downloadAuthorizedBlob: async (token: string, url: string, fallbackName: string) => {
    const resp = await fetch(url, { headers: { Authorization: `Bearer ${token}` } });
    if (!resp.ok) {
      throw new Error(`Export failed (HTTP ${resp.status})`);
    }
    const blob = await resp.blob();
    const disposition = resp.headers.get("content-disposition") || "";
    const match = disposition.match(/filename="?([^"]+)"?/i);
    const filename = match ? match[1] : fallbackName;
    const objUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = objUrl;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(objUrl);
  },
};
