import { CheckCircle2, Clock, Cpu, Loader2, XCircle } from "lucide-react";
import type { ProcessingJob } from "../types";

interface ProcessingStepperProps {
  job: ProcessingJob | null;
}

const STAGES = [
  { key: "queued", label: "Queued" },
  { key: "extracting_frames", label: "Frames & Telemetry" },
  { key: "detecting_tracking", label: "YOLO + Tracking" },
  { key: "georeferencing", label: "3D Georeferencing" },
  { key: "rendering_video", label: "Annotated Video" },
  { key: "completed", label: "Complete" },
];

export function ProcessingStepper({ job }: ProcessingStepperProps) {
  if (!job) {
    return null;
  }

  const currentIdx = STAGES.findIndex((s) => s.key === job.stage);
  const isFailed = job.status === "failed";

  return (
    <section
      aria-label="Live pipeline processing state"
      className="rounded-xl border border-slate-800 bg-slate-900/90 px-4 py-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          {job.status === "completed" ? (
            <CheckCircle2 className="h-4 w-4 text-emerald-400" aria-hidden="true" />
          ) : isFailed ? (
            <XCircle className="h-4 w-4 text-rose-400" aria-hidden="true" />
          ) : (
            <Loader2 className="h-4 w-4 animate-spin text-cyan-400" aria-hidden="true" />
          )}
          <span className="text-xs font-semibold uppercase tracking-wide text-slate-100">
            Pipeline Job: {job.status} ({job.stage.replaceAll("_", " ")})
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-300">
          {job.vision_backend && (
            <span className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-950 px-2 py-0.5">
              <Cpu className="h-3 w-3 text-cyan-400" aria-hidden="true" />
              {job.vision_backend} / {job.inference_device}
              {job.avg_inference_ms !== null && ` (${job.avg_inference_ms.toFixed(1)} ms/frame)`}
            </span>
          )}
          <span>
            Frames: <strong>{job.frames_processed}</strong> / {job.total_frames || "?"} · Sampled:{" "}
            <strong>{job.sampled_frames}</strong> · Skipped dups:{" "}
            <strong>{job.skipped_duplicates}</strong>
          </span>
          <span>
            Detections: <strong>{job.detections_count}</strong> ({job.unique_tracks_count} tracks)
          </span>
        </div>
      </div>

      {/* Real stage indicators */}
      <ol className="mt-2.5 grid grid-cols-2 gap-1.5 sm:grid-cols-3 lg:grid-cols-6">
        {STAGES.map((st, idx) => {
          const isDone = job.status === "completed" || (!isFailed && currentIdx > idx);
          const isCurrent = !isFailed && job.status !== "completed" && currentIdx === idx;
          return (
            <li
              key={st.key}
              className={`flex items-center gap-1.5 rounded-md border px-2 py-1 text-[11px] ${
                isDone
                  ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-200"
                  : isCurrent
                    ? "border-cyan-500/60 bg-cyan-500/15 text-cyan-100 font-semibold"
                    : "border-slate-800 bg-slate-950/60 text-slate-500"
              }`}
            >
              {isDone ? (
                <CheckCircle2 className="h-3 w-3 shrink-0" aria-hidden="true" />
              ) : isCurrent ? (
                <Loader2 className="h-3 w-3 shrink-0 animate-spin" aria-hidden="true" />
              ) : (
                <Clock className="h-3 w-3 shrink-0" aria-hidden="true" />
              )}
              <span className="truncate">{st.label}</span>
            </li>
          );
        })}
      </ol>

      {isFailed && job.error_message && (
        <p role="alert" className="mt-2 rounded bg-rose-950/70 px-2.5 py-1.5 text-xs text-rose-200">
          {job.error_message}
        </p>
      )}
    </section>
  );
}
