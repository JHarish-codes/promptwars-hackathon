import {
  AlertTriangle,
  CheckCircle2,
  Compass,
  FlaskConical,
  Info,
  X,
  XCircle,
} from "lucide-react";
import type { Detection } from "../types";

interface DetectionInspectorProps {
  detection: Detection | null;
  onClose: () => void;
  onJumpToTimestamp: (sec: number) => void;
}

export function DetectionInspector({
  detection,
  onClose,
  onJumpToTimestamp,
}: DetectionInspectorProps) {
  if (!detection) return null;

  const statusBadge =
    detection.georeferencing_status === "georeferenced" ? (
      <span className="inline-flex items-center gap-1 rounded border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 text-[11px] font-semibold text-emerald-200">
        <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
        GEOREFERENCED
      </span>
    ) : detection.georeferencing_status === "approximate" ? (
      <span className="inline-flex items-center gap-1 rounded border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 text-[11px] font-semibold text-amber-200">
        <AlertTriangle className="h-3.5 w-3.5" aria-hidden="true" />
        APPROXIMATE
      </span>
    ) : (
      <span className="inline-flex items-center gap-1 rounded border border-rose-500/40 bg-rose-500/15 px-2 py-0.5 text-[11px] font-semibold text-rose-200">
        <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
        UNGEOREFERENCED
      </span>
    );

  return (
    <aside
      aria-label="Selected detection inspector"
      className="rounded-xl border border-slate-700 bg-slate-900 p-3.5 text-xs shadow-xl"
    >
      <div className="flex items-start justify-between gap-2 border-b border-slate-800 pb-2.5">
        <div>
          <div className="flex items-center gap-2">
            <span className="text-sm font-semibold capitalize text-slate-100">
              {detection.object_class}
            </span>
            {detection.track_id !== null && (
              <span className="rounded bg-cyan-500/20 px-1.5 py-0.5 font-mono text-[11px] text-cyan-200">
                Track #{detection.track_id}
              </span>
            )}
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-1.5">
            {statusBadge}
            {detection.data_origin.includes("demo") && (
              <span className="inline-flex items-center gap-1 rounded border border-amber-500/40 bg-amber-500/10 px-1.5 py-0.5 text-[10px] text-amber-200">
                <FlaskConical className="h-3 w-3" aria-hidden="true" />
                DEMO DATA
              </span>
            )}
          </div>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close detection details"
          className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>

      <dl className="mt-3 grid grid-cols-2 gap-x-3 gap-y-2">
        <div>
          <dt className="text-[11px] text-slate-400">Model Confidence</dt>
          <dd className="font-mono font-semibold text-slate-100">
            {(detection.confidence * 100).toFixed(1)}%
          </dd>
        </div>
        <div>
          <dt className="text-[11px] text-slate-400">Timestamp / Frame</dt>
          <dd className="font-mono text-slate-100">
            <button
              type="button"
              onClick={() => onJumpToTimestamp(detection.timestamp_sec)}
              className="underline decoration-cyan-500/60 underline-offset-2 hover:text-cyan-300"
            >
              t={detection.timestamp_sec.toFixed(2)}s
            </button>{" "}
            (F:{detection.frame_index})
          </dd>
        </div>
        <div>
          <dt className="text-[11px] text-slate-400">Estimated Coordinates</dt>
          <dd className="font-mono text-slate-100">
            {detection.latitude !== null && detection.longitude !== null
              ? `${detection.latitude.toFixed(6)}, ${detection.longitude.toFixed(6)}`
              : "Unavailable (not fabricated)"}
          </dd>
        </div>
        <div>
          <dt className="text-[11px] text-slate-400">Slant Range / Drone AGL</dt>
          <dd className="font-mono text-slate-100">
            {detection.slant_range_m !== null ? `${detection.slant_range_m.toFixed(1)} m` : "—"} /{" "}
            {detection.drone_alt_m !== null ? `${detection.drone_alt_m.toFixed(1)} m` : "—"}
          </dd>
        </div>
        <div>
          <dt className="text-[11px] text-slate-400">Ground Anchor (px)</dt>
          <dd className="font-mono text-slate-200">
            ({detection.pixel_anchor_x.toFixed(1)}, {detection.pixel_anchor_y.toFixed(1)})
          </dd>
        </div>
        <div>
          <dt className="text-[11px] text-slate-400">Model Source</dt>
          <dd className="font-mono text-slate-200">{detection.source}</dd>
        </div>
      </dl>

      {detection.georeferencing_note && (
        <div className="mt-3 flex items-start gap-2 rounded-lg border border-slate-700 bg-slate-950 p-2 text-[11px] text-slate-300">
          <Compass className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-400" aria-hidden="true" />
          <span>{detection.georeferencing_note}</span>
        </div>
      )}

      <div className="mt-2.5 flex items-start gap-2 rounded-lg border border-slate-800 bg-slate-950/70 p-2 text-[11px] text-slate-400">
        <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-cyan-400" aria-hidden="true" />
        <span>
          Candidate AI detection only. Confirm visually in annotated video before rescue dispatch.
        </span>
      </div>
    </aside>
  );
}
