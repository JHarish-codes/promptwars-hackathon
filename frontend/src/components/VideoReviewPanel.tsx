import { useEffect, useRef, useState } from "react";
import { Download, Film, RefreshCw } from "lucide-react";
import { api } from "../api/client";
import type { Detection, DetectionSummary, UploadedFile } from "../types";

interface VideoReviewPanelProps {
  token: string;
  files: UploadedFile[];
  summary: DetectionSummary | null;
  detections: Detection[];
  seekTimestamp: number | null;
  onTimeUpdate: (sec: number) => void;
  onSelectDetection: (det: Detection) => void;
}

export function VideoReviewPanel({
  token,
  files,
  summary,
  detections,
  seekTimestamp,
  onTimeUpdate,
  onSelectDetection,
}: VideoReviewPanelProps) {
  const mediaFiles = files.filter((f) => f.file_kind === "video" || f.file_kind === "image");
  const primaryFile = mediaFiles[0] || null;
  const [variant, setVariant] = useState<"annotated" | "original">("annotated");
  const [streamUrl, setStreamUrl] = useState<string | null>(null);
  const [loadingUrl, setLoadingUrl] = useState(false);
  const [streamError, setStreamError] = useState<string | null>(null);
  const videoRef = useRef<HTMLVideoElement | null>(null);

  useEffect(() => {
    if (!primaryFile) {
      setStreamUrl(null);
      return;
    }
    const desiredVariant =
      variant === "annotated" && !primaryFile.has_annotated ? "original" : variant;
    let active = true;
    setLoadingUrl(true);
    setStreamError(null);
    api
      .getStreamToken(token, primaryFile.id, desiredVariant)
      .then((res) => {
        if (active) setStreamUrl(res.stream_url);
      })
      .catch((err) => {
        if (active) setStreamError(err instanceof Error ? err.message : "Failed to load media stream");
      })
      .finally(() => {
        if (active) setLoadingUrl(false);
      });
    return () => {
      active = false;
    };
  }, [token, primaryFile, primaryFile?.id, primaryFile?.has_annotated, variant]);

  useEffect(() => {
    if (seekTimestamp !== null && videoRef.current) {
      videoRef.current.currentTime = seekTimestamp;
    }
  }, [seekTimestamp]);

  const effectiveVariant =
    primaryFile && variant === "annotated" && !primaryFile.has_annotated ? "original" : variant;

  return (
    <section
      aria-label="Annotated video and detection statistics"
      className="grid grid-cols-1 gap-4 xl:grid-cols-12"
    >
      {/* Video / Image Viewer */}
      <div className="rounded-xl border border-slate-800 bg-slate-900 p-3 xl:col-span-7">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
          <div className="flex items-center gap-2 text-xs font-semibold text-slate-100">
            <Film className="h-4 w-4 text-cyan-400" aria-hidden="true" />
            UAV Media Playback
            {primaryFile && (
              <span className="font-normal text-slate-400">({primaryFile.original_filename})</span>
            )}
          </div>

          {primaryFile && (
            <div className="flex items-center gap-2">
              <div className="flex rounded-md border border-slate-700 bg-slate-950 p-0.5 text-[11px]">
                <button
                  type="button"
                  disabled={!primaryFile.has_annotated}
                  onClick={() => setVariant("annotated")}
                  className={`rounded px-2 py-0.5 ${
                    effectiveVariant === "annotated"
                      ? "bg-cyan-500/20 text-cyan-200"
                      : "text-slate-400 hover:text-slate-200 disabled:opacity-40"
                  }`}
                >
                  Annotated
                </button>
                <button
                  type="button"
                  onClick={() => setVariant("original")}
                  className={`rounded px-2 py-0.5 ${
                    effectiveVariant === "original"
                      ? "bg-cyan-500/20 text-cyan-200"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  Original
                </button>
              </div>
              {primaryFile.has_annotated && (
                <button
                  type="button"
                  onClick={() =>
                    void api.downloadAuthorizedBlob(
                      token,
                      `/api/v1/uploads/${primaryFile.id}/download?kind=annotated`,
                      `annotated_${primaryFile.original_filename}`
                    )
                  }
                  className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-950 px-2 py-1 text-[11px] text-slate-200 hover:bg-slate-800"
                >
                  <Download className="h-3 w-3" aria-hidden="true" />
                  Download Annotated
                </button>
              )}
            </div>
          )}
        </div>

        <div className="mt-3 flex min-h-[260px] items-center justify-center rounded-lg border border-slate-800 bg-slate-950">
          {!primaryFile ? (
            <p className="text-xs text-slate-400">Upload a UAV video or image to preview playback here.</p>
          ) : loadingUrl ? (
            <span className="inline-flex items-center gap-2 text-xs text-slate-400">
              <RefreshCw className="h-4 w-4 animate-spin" aria-hidden="true" />
              Authorizing media stream...
            </span>
          ) : streamError ? (
            <p role="alert" className="text-xs text-rose-300">
              {streamError}
            </p>
          ) : streamUrl && primaryFile.file_kind === "image" ? (
            <img
              src={streamUrl}
              alt={`${effectiveVariant} UAV frame`}
              className="max-h-[320px] w-auto rounded object-contain"
            />
          ) : streamUrl ? (
            <video
              ref={videoRef}
              key={streamUrl}
              src={streamUrl}
              controls
              onTimeUpdate={(e) => onTimeUpdate(e.currentTarget.currentTime)}
              className="max-h-[320px] w-full rounded bg-black"
            />
          ) : null}
        </div>
      </div>

      {/* Detection Stats & Clickable Table */}
      <div className="flex flex-col rounded-xl border border-slate-800 bg-slate-900 p-3 xl:col-span-5">
        <h2 className="border-b border-slate-800 pb-2 text-xs font-semibold text-slate-100">
          Detection &amp; Tracking Summary
        </h2>

        <div className="mt-2.5 grid grid-cols-3 gap-2 text-center">
          <div className="rounded-lg border border-slate-800 bg-slate-950 p-2">
            <div className="text-[10px] uppercase text-slate-400">Unique Tracks</div>
            <div className="mt-0.5 font-mono text-lg font-bold text-cyan-300">
              {summary?.unique_tracks ?? 0}
            </div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950 p-2">
            <div className="text-[10px] uppercase text-slate-400">People Tracks</div>
            <div className="mt-0.5 font-mono text-lg font-bold text-amber-300">
              {summary?.unique_people_tracks ?? 0}
            </div>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950 p-2">
            <div className="text-[10px] uppercase text-slate-400">Avg Conf</div>
            <div className="mt-0.5 font-mono text-lg font-bold text-emerald-300">
              {summary?.average_confidence ? `${(summary.average_confidence * 100).toFixed(0)}%` : "—"}
            </div>
          </div>
        </div>

        {summary && Object.keys(summary.unique_tracks_by_class).length > 0 && (
          <div className="mt-2.5 flex flex-wrap gap-1.5">
            {Object.entries(summary.unique_tracks_by_class).map(([cls, cnt]) => (
              <span
                key={cls}
                className="rounded border border-slate-700 bg-slate-950 px-2 py-0.5 text-[11px] text-slate-200"
              >
                <span className="capitalize">{cls}</span>: <strong>{cnt}</strong> tracks (
                {summary.by_class[cls] ?? 0} dets)
              </span>
            ))}
          </div>
        )}

        <div className="mt-3 max-h-[190px] flex-1 overflow-y-auto rounded-lg border border-slate-800">
          <table className="w-full text-left text-[11px]">
            <thead className="sticky top-0 bg-slate-950 text-slate-400">
              <tr>
                <th className="px-2 py-1.5">Track / Class</th>
                <th className="px-2 py-1.5">Conf</th>
                <th className="px-2 py-1.5">Time</th>
                <th className="px-2 py-1.5">Georef</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {detections.length === 0 ? (
                <tr>
                  <td colSpan={4} className="px-3 py-6 text-center text-slate-500">
                    Run detection pipeline to view tracked detections.
                  </td>
                </tr>
              ) : (
                detections.slice(0, 120).map((det) => (
                  <tr
                    key={det.id}
                    onClick={() => onSelectDetection(det)}
                    className="cursor-pointer hover:bg-slate-800/60"
                  >
                    <td className="px-2 py-1.5 font-medium text-slate-200">
                      {det.track_id !== null ? `#${det.track_id} ` : ""}
                      <span className="capitalize">{det.object_class}</span>
                    </td>
                    <td className="px-2 py-1.5 font-mono text-slate-300">
                      {(det.confidence * 100).toFixed(0)}%
                    </td>
                    <td className="px-2 py-1.5 font-mono text-slate-300">
                      {det.timestamp_sec.toFixed(1)}s
                    </td>
                    <td className="px-2 py-1.5">
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                          det.georeferencing_status === "georeferenced"
                            ? "bg-emerald-500/15 text-emerald-300"
                            : det.georeferencing_status === "approximate"
                              ? "bg-amber-500/15 text-amber-300"
                              : "bg-rose-500/15 text-rose-300"
                        }`}
                      >
                        {det.georeferencing_status}
                      </span>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}
