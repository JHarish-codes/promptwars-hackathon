import {
  Activity,
  FlaskConical,
  LogOut,
  MapPin,
  Radio,
  ShieldCheck,
  Target,
} from "lucide-react";
import type { AuthSession, DetectionSummary, Mission, ProcessingJob } from "../types";

interface TopBarProps {
  session: AuthSession;
  activeMission: Mission | null;
  activeJob: ProcessingJob | null;
  summary: DetectionSummary | null;
  activeTab: "command" | "accuracy" | "logs";
  onTabChange: (tab: "command" | "accuracy" | "logs") => void;
  onLogout: () => void;
}

export function TopBar({
  session,
  activeMission,
  activeJob,
  summary,
  activeTab,
  onTabChange,
  onLogout,
}: TopBarProps) {
  const statusLabel = activeJob?.status || activeMission?.status || "idle";

  return (
    <header className="border-b border-slate-800 bg-slate-900/95 px-4 py-2.5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg border border-cyan-500/40 bg-cyan-500/10 text-cyan-300">
            <Radio className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-base font-semibold tracking-wide text-slate-100">
                MEETPU AI <span className="text-sm font-normal text-cyan-300">(மீட்பு AI)</span>
              </h1>
              <span className="rounded border border-slate-700 bg-slate-800 px-2 py-0.5 text-[11px] font-medium text-slate-300">
                Phases 1–3 Slice
              </span>
              {activeMission?.is_demo && (
                <span className="inline-flex items-center gap-1 rounded border border-amber-500/50 bg-amber-500/15 px-2 py-0.5 text-[11px] font-semibold text-amber-200">
                  <FlaskConical className="h-3.5 w-3.5" aria-hidden="true" />
                  DEMO MODE (Simulated Telemetry + Live YOLO)
                </span>
              )}
            </div>
            <p className="text-xs text-slate-400">
              {activeMission ? (
                <span>
                  Mission: <strong className="text-slate-200">{activeMission.name}</strong> ·{" "}
                  <span className="uppercase">{activeMission.disaster_type}</span> ·{" "}
                  {activeMission.location_name}
                </span>
              ) : (
                "Select or create a mission, or load Demo Mode to inspect the UAV pipeline."
              )}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {activeMission && (
            <div className="hidden items-center gap-3 rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-1.5 text-xs xl:flex">
              <span className="inline-flex items-center gap-1.5 text-slate-300">
                <Activity className="h-3.5 w-3.5 text-cyan-400" aria-hidden="true" />
                Status: <strong className="uppercase text-slate-100">{statusLabel}</strong>
              </span>
              <span className="text-slate-700">|</span>
              <span className="text-slate-300">
                Tracks: <strong className="text-slate-100">{summary?.unique_tracks ?? 0}</strong>
              </span>
              <span className="text-slate-300">
                People Tracks:{" "}
                <strong className="text-amber-300">{summary?.unique_people_tracks ?? 0}</strong>
              </span>
              <span className="inline-flex items-center gap-1 text-slate-300">
                <MapPin className="h-3.5 w-3.5 text-emerald-400" aria-hidden="true" />
                Georef:{" "}
                <strong className="text-emerald-300">
                  {(summary?.georef_status_counts["georeferenced"] ?? 0) +
                    (summary?.georef_status_counts["approximate"] ?? 0)}
                </strong>
              </span>
            </div>
          )}

          <nav aria-label="Primary workspace views" role="tablist" className="flex rounded-lg border border-slate-800 bg-slate-950 p-0.5">
            {(
              [
                { id: "command", label: "Command Map & Video" },
                { id: "accuracy", label: "Georef Accuracy" },
                { id: "logs", label: "Pipeline Logs" },
              ] as const
            ).map((tab) => (
              <button
                key={tab.id}
                role="tab"
                aria-selected={activeTab === tab.id}
                onClick={() => onTabChange(tab.id)}
                className={`rounded-md px-3 py-1.5 text-xs font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400 ${
                  activeTab === tab.id
                    ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </nav>

          <div className="flex items-center gap-2 rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-1 text-xs">
            <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" aria-hidden="true" />
            <span className="text-slate-200">{session.username}</span>
            <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] uppercase text-slate-300">
              {session.role}
            </span>
            <button
              type="button"
              onClick={onLogout}
              aria-label="Sign out"
              className="ml-1 rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400"
            >
              <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
            </button>
          </div>
        </div>
      </div>

      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-slate-800/80 pt-1.5 text-[11px] text-slate-400">
        <span className="inline-flex items-center gap-1.5">
          <Target className="h-3.5 w-3.5 text-amber-400" aria-hidden="true" />
          Verification notice: AI detections are candidate observations — NOT confirmed rescue cases. Human verification is required.
        </span>
        <span>Phase 4+ (Flood segmentation, Damage assessment, Multi-Agent Triage, Dispatch) intentionally deferred until milestone approval.</span>
      </div>
    </header>
  );
}
