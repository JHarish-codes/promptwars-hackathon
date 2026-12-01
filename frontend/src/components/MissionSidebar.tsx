import { useState, type FormEvent } from "react";
import {
  FileText,
  Film,
  FlaskConical,
  FolderPlus,
  Play,
  Settings2,
  Trash2,
  Upload,
} from "lucide-react";
import type { Mission, UploadedFile } from "../types";

interface MissionSidebarProps {
  missions: Mission[];
  selectedMissionId: string | null;
  files: UploadedFile[];
  isOperator: boolean;
  busyAction: string | null;
  errorMsg: string | null;
  onSelectMission: (id: string) => void;
  onCreateMission: (payload: {
    name: string;
    disaster_type: string;
    location_name: string;
    center_lat?: number | null;
    center_lon?: number | null;
  }) => Promise<void>;
  onLaunchDemo: () => Promise<void>;
  onDeleteMission: (id: string) => Promise<void>;
  onUploadFile: (
    kind: "video" | "image" | "telemetry" | "camera_calibration",
    file: File
  ) => Promise<void>;
  onStartPipeline: (options: {
    sample_fps: number;
    conf_threshold: number;
    allow_nadir_fallback: boolean;
    preferred_backend: string;
  }) => Promise<void>;
}

export function MissionSidebar({
  missions,
  selectedMissionId,
  files,
  isOperator,
  busyAction,
  errorMsg,
  onSelectMission,
  onCreateMission,
  onLaunchDemo,
  onDeleteMission,
  onUploadFile,
  onStartPipeline,
}: MissionSidebarProps) {
  const [name, setName] = useState("");
  const [disasterType, setDisasterType] = useState("flood");
  const [locationName, setLocationName] = useState("");
  const [sampleFps, setSampleFps] = useState(2.0);
  const [confThreshold, setConfThreshold] = useState(0.28);
  const [preferredBackend, setPreferredBackend] = useState("auto");
  const [allowNadirFallback, setAllowNadirFallback] = useState(true);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !locationName.trim()) return;
    await onCreateMission({
      name: name.trim(),
      disaster_type: disasterType,
      location_name: locationName.trim(),
    });
    setName("");
    setLocationName("");
  };

  const hasMedia = files.some((f) => f.file_kind === "video" || f.file_kind === "image");

  return (
    <aside
      aria-label="Mission and upload controls"
      className="flex h-full flex-col gap-4 overflow-y-auto border-r border-slate-800 bg-slate-900/70 p-3.5"
    >
      {errorMsg && (
        <div
          role="alert"
          className="rounded-lg border border-rose-500/50 bg-rose-950/60 px-3 py-2 text-xs text-rose-200"
        >
          {errorMsg}
        </div>
      )}

      {/* Demo Mode Quick Launcher */}
      <section className="rounded-xl border border-amber-500/30 bg-amber-950/20 p-3">
        <div className="flex items-center justify-between gap-2">
          <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-amber-200">
            <FlaskConical className="h-4 w-4" aria-hidden="true" />
            DEMO MODE Sample Dataset
          </span>
        </div>
        <p className="mt-1 text-[11px] leading-relaxed text-slate-300">
          Creates a labeled demo mission with sample UAV clip + simulated Adyar telemetry and runs live YOLO + georeferencing.
        </p>
        <button
          type="button"
          disabled={!isOperator || busyAction !== null}
          onClick={() => void onLaunchDemo()}
          className="mt-2.5 flex w-full items-center justify-center gap-2 rounded-lg border border-amber-400/50 bg-amber-500/20 px-3 py-2 text-xs font-semibold text-amber-100 transition hover:bg-amber-500/30 disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-amber-400"
        >
          <Play className="h-3.5 w-3.5" aria-hidden="true" />
          {busyAction === "demo" ? "Launching Demo Pipeline..." : "Load Demo Mission & Analyze"}
        </button>
      </section>

      {/* Mission Selector */}
      <section aria-labelledby="missions-heading" className="space-y-2">
        <h2 id="missions-heading" className="text-xs font-semibold uppercase tracking-wider text-slate-400">
          Missions ({missions.length})
        </h2>
        <div className="max-h-48 space-y-1.5 overflow-y-auto pr-1">
          {missions.length === 0 ? (
            <p className="rounded-lg border border-dashed border-slate-800 p-3 text-xs text-slate-400">
              No missions yet. Create one below or load Demo Mode.
            </p>
          ) : (
            missions.map((m) => {
              const selected = m.id === selectedMissionId;
              return (
                <div
                  key={m.id}
                  className={`flex items-center justify-between gap-2 rounded-lg border px-2.5 py-2 text-xs transition ${
                    selected
                      ? "border-cyan-500/60 bg-cyan-950/40 text-slate-100"
                      : "border-slate-800 bg-slate-950/60 text-slate-300 hover:border-slate-700"
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => onSelectMission(m.id)}
                    className="flex-1 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400 rounded"
                  >
                    <div className="flex items-center gap-1.5 font-medium">
                      <span className="truncate">{m.name}</span>
                      {m.is_demo && (
                        <span className="shrink-0 rounded bg-amber-500/20 px-1 py-0.5 text-[10px] text-amber-200">
                          DEMO
                        </span>
                      )}
                    </div>
                    <div className="mt-0.5 text-[11px] text-slate-400">
                      {m.disaster_type.toUpperCase()} · {m.unique_tracks_count} tracks ·{" "}
                      {m.georeferenced_count} georef
                    </div>
                  </button>
                  {isOperator && (
                    <button
                      type="button"
                      aria-label={`Delete mission ${m.name}`}
                      onClick={() => void onDeleteMission(m.id)}
                      className="rounded p-1 text-slate-400 hover:bg-rose-950/60 hover:text-rose-300 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-400"
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  )}
                </div>
              );
            })
          )}
        </div>
      </section>

      {/* Create Mission Form */}
      {isOperator && (
        <section aria-labelledby="create-mission-heading" className="rounded-xl border border-slate-800 bg-slate-950/60 p-3">
          <h2 id="create-mission-heading" className="flex items-center gap-1.5 text-xs font-semibold text-slate-200">
            <FolderPlus className="h-3.5 w-3.5 text-cyan-400" aria-hidden="true" />
            New Mission
          </h2>
          <form onSubmit={(e) => void handleCreate(e)} className="mt-2 space-y-2">
            <div>
              <label htmlFor="mission-name" className="block text-[11px] text-slate-400">
                Mission Name
              </label>
              <input
                id="mission-name"
                type="text"
                required
                minLength={2}
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Velachery Sector-4 Recon"
                className="mt-0.5 w-full rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 focus:border-cyan-400 focus:outline-none"
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label htmlFor="disaster-type" className="block text-[11px] text-slate-400">
                  Disaster
                </label>
                <select
                  id="disaster-type"
                  value={disasterType}
                  onChange={(e) => setDisasterType(e.target.value)}
                  className="mt-0.5 w-full rounded-md border border-slate-700 bg-slate-900 px-2 py-1.5 text-xs text-slate-100 focus:border-cyan-400 focus:outline-none"
                >
                  <option value="flood">Flood (Primary)</option>
                  <option value="cyclone">Cyclone</option>
                  <option value="earthquake">Earthquake</option>
                  <option value="landslide">Landslide</option>
                  <option value="other">Other</option>
                </select>
              </div>
              <div>
                <label htmlFor="mission-loc" className="block text-[11px] text-slate-400">
                  Location
                </label>
                <input
                  id="mission-loc"
                  type="text"
                  required
                  minLength={2}
                  value={locationName}
                  onChange={(e) => setLocationName(e.target.value)}
                  placeholder="Chennai"
                  className="mt-0.5 w-full rounded-md border border-slate-700 bg-slate-900 px-2 py-1.5 text-xs text-slate-100 placeholder:text-slate-500 focus:border-cyan-400 focus:outline-none"
                />
              </div>
            </div>
            <button
              type="submit"
              disabled={busyAction !== null}
              className="w-full rounded-lg border border-cyan-500/40 bg-cyan-500/15 py-1.5 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/25 disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400"
            >
              Create Mission
            </button>
          </form>
        </section>
      )}

      {/* Validated Data Upload & Pipeline Launch */}
      {selectedMissionId && (
        <section aria-labelledby="uploads-heading" className="space-y-3 rounded-xl border border-slate-800 bg-slate-950/60 p-3">
          <h2 id="uploads-heading" className="flex items-center gap-1.5 text-xs font-semibold text-slate-200">
            <Upload className="h-3.5 w-3.5 text-cyan-400" aria-hidden="true" />
            Mission Data &amp; Analysis
          </h2>

          {isOperator && (
            <div className="space-y-2 text-xs">
              <div>
                <label htmlFor="upload-video" className="block text-[11px] text-slate-300">
                  1. UAV Video (.mp4, .mov, .avi, .mkv, .webm)
                </label>
                <input
                  id="upload-video"
                  type="file"
                  accept=".mp4,.mov,.avi,.mkv,.webm"
                  disabled={busyAction !== null}
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) void onUploadFile("video", f);
                    e.currentTarget.value = "";
                  }}
                  className="mt-1 block w-full text-[11px] text-slate-300 file:mr-2 file:rounded file:border file:border-slate-700 file:bg-slate-800 file:px-2 file:py-1 file:text-[11px] file:text-slate-200 hover:file:bg-slate-700"
                />
              </div>

              <div>
                <label htmlFor="upload-image" className="block text-[11px] text-slate-300">
                  Or UAV Image (.jpg, .png, .tif)
                </label>
                <input
                  id="upload-image"
                  type="file"
                  accept=".jpg,.jpeg,.png,.tif,.tiff"
                  disabled={busyAction !== null}
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) void onUploadFile("image", f);
                    e.currentTarget.value = "";
                  }}
                  className="mt-1 block w-full text-[11px] text-slate-300 file:mr-2 file:rounded file:border file:border-slate-700 file:bg-slate-800 file:px-2 file:py-1 file:text-[11px] file:text-slate-200 hover:file:bg-slate-700"
                />
              </div>

              <div>
                <label htmlFor="upload-telemetry" className="block text-[11px] text-slate-300">
                  2. Flight Telemetry (.csv or .srt)
                </label>
                <input
                  id="upload-telemetry"
                  type="file"
                  accept=".csv,.srt"
                  disabled={busyAction !== null}
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) void onUploadFile("telemetry", f);
                    e.currentTarget.value = "";
                  }}
                  className="mt-1 block w-full text-[11px] text-slate-300 file:mr-2 file:rounded file:border file:border-slate-700 file:bg-slate-800 file:px-2 file:py-1 file:text-[11px] file:text-slate-200 hover:file:bg-slate-700"
                />
              </div>

              <div>
                <label htmlFor="upload-calib" className="block text-[11px] text-slate-300">
                  3. Camera Intrinsics JSON (optional)
                </label>
                <input
                  id="upload-calib"
                  type="file"
                  accept=".json"
                  disabled={busyAction !== null}
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) void onUploadFile("camera_calibration", f);
                    e.currentTarget.value = "";
                  }}
                  className="mt-1 block w-full text-[11px] text-slate-300 file:mr-2 file:rounded file:border file:border-slate-700 file:bg-slate-800 file:px-2 file:py-1 file:text-[11px] file:text-slate-200 hover:file:bg-slate-700"
                />
              </div>
            </div>
          )}

          {/* Uploaded files inventory */}
          <div className="space-y-1">
            <p className="text-[11px] font-medium text-slate-400">
              Attached Files ({files.length})
            </p>
            {files.length === 0 ? (
              <p className="text-[11px] text-slate-500">No files uploaded to this mission yet.</p>
            ) : (
              <ul className="space-y-1">
                {files.map((f) => (
                  <li
                    key={f.id}
                    className="flex items-center justify-between gap-2 rounded border border-slate-800 bg-slate-900 px-2 py-1 text-[11px]"
                  >
                    <span className="flex items-center gap-1.5 truncate text-slate-200">
                      {f.file_kind === "video" || f.file_kind === "image" ? (
                        <Film className="h-3 w-3 shrink-0 text-cyan-400" aria-hidden="true" />
                      ) : (
                        <FileText className="h-3 w-3 shrink-0 text-emerald-400" aria-hidden="true" />
                      )}
                      <span className="truncate">{f.original_filename}</span>
                    </span>
                    <span className="shrink-0 rounded bg-slate-800 px-1.5 py-0.5 text-[10px] uppercase text-slate-300">
                      {f.file_kind.replace("telemetry_", "")}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          {/* Pipeline parameters & Run button */}
          {isOperator && (
            <div className="space-y-2 border-t border-slate-800 pt-2.5">
              <div className="flex items-center gap-1.5 text-[11px] font-medium text-slate-300">
                <Settings2 className="h-3.5 w-3.5 text-cyan-400" aria-hidden="true" />
                Pipeline Parameters
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label htmlFor="sample-fps" className="block text-[10px] text-slate-400">
                    Sample FPS
                  </label>
                  <input
                    id="sample-fps"
                    type="number"
                    min={0.5}
                    max={15}
                    step={0.5}
                    value={sampleFps}
                    onChange={(e) => setSampleFps(Number(e.target.value))}
                    className="mt-0.5 w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-100"
                  />
                </div>
                <div>
                  <label htmlFor="conf-thresh" className="block text-[10px] text-slate-400">
                    Confidence
                  </label>
                  <input
                    id="conf-thresh"
                    type="number"
                    min={0.1}
                    max={0.9}
                    step={0.02}
                    value={confThreshold}
                    onChange={(e) => setConfThreshold(Number(e.target.value))}
                    className="mt-0.5 w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-100"
                  />
                </div>
              </div>
              <div>
                <label htmlFor="vision-backend" className="block text-[10px] text-slate-400">
                  Vision Runtime
                </label>
                <select
                  id="vision-backend"
                  value={preferredBackend}
                  onChange={(e) => setPreferredBackend(e.target.value)}
                  className="mt-0.5 w-full rounded border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-100"
                >
                  <option value="auto">Auto (Prefer ONNX Edge)</option>
                  <option value="onnx">ONNX Runtime (CPU/Edge)</option>
                  <option value="ultralytics">Ultralytics PyTorch</option>
                </select>
              </div>
              <label className="flex items-center gap-2 text-[11px] text-slate-300">
                <input
                  type="checkbox"
                  checked={allowNadirFallback}
                  onChange={(e) => setAllowNadirFallback(e.target.checked)}
                  className="rounded border-slate-700 bg-slate-900 text-cyan-500"
                />
                Allow approximate nadir fallback if yaw/pitch missing
              </label>

              <button
                type="button"
                disabled={!hasMedia || busyAction !== null}
                onClick={() =>
                  void onStartPipeline({
                    sample_fps: sampleFps,
                    conf_threshold: confThreshold,
                    allow_nadir_fallback: allowNadirFallback,
                    preferred_backend: preferredBackend,
                  })
                }
                className="flex w-full items-center justify-center gap-2 rounded-lg bg-cyan-500 px-3 py-2 text-xs font-semibold text-slate-950 transition hover:bg-cyan-400 disabled:cursor-not-allowed disabled:opacity-40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-300"
              >
                <Play className="h-3.5 w-3.5" aria-hidden="true" />
                {busyAction === "job" ? "Starting Pipeline..." : "Run Detection & Georeference"}
              </button>
            </div>
          )}
        </section>
      )}
    </aside>
  );
}
