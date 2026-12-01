import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Lock, Radio, Shield } from "lucide-react";
import { api, loadStoredSession, saveStoredSession } from "./api/client";
import { CommandMap } from "./components/CommandMap";
import { DetectionInspector } from "./components/DetectionInspector";
import { GeorefAccuracyPanel } from "./components/GeorefAccuracyPanel";
import { MissionSidebar } from "./components/MissionSidebar";
import { ProcessingStepper } from "./components/ProcessingStepper";
import { TopBar } from "./components/TopBar";
import { VideoReviewPanel } from "./components/VideoReviewPanel";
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
} from "./types";

export function App() {
  const [session, setSession] = useState<AuthSession | null>(() => loadStoredSession());
  const [authConfig, setAuthConfig] = useState<AuthConfig | null>(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);
  const [authBusy, setAuthBusy] = useState(false);

  const [missions, setMissions] = useState<Mission[]>([]);
  const [selectedMissionId, setSelectedMissionId] = useState<string | null>(null);
  const [files, setFiles] = useState<UploadedFile[]>([]);
  const [telemetry, setTelemetry] = useState<TelemetryPoint[]>([]);
  const [jobs, setJobs] = useState<ProcessingJob[]>([]);
  const [detections, setDetections] = useState<Detection[]>([]);
  const [summary, setSummary] = useState<DetectionSummary | null>(null);
  const [validations, setValidations] = useState<GeorefValidationRun[]>([]);
  const [selectedDetection, setSelectedDetection] = useState<Detection | null>(null);

  const [activeTab, setActiveTab] = useState<"command" | "accuracy" | "logs">("command");
  const [videoTimeSec, setVideoTimeSec] = useState(0);
  const [seekTimestamp, setSeekTimestamp] = useState<number | null>(null);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    api
      .getAuthConfig()
      .then(setAuthConfig)
      .catch(() => setAuthConfig({ demo_login_enabled: false, roles: ["operator", "viewer"] }));
  }, []);

  const handleLogout = useCallback(() => {
    saveStoredSession(null);
    setSession(null);
    setMissions([]);
    setSelectedMissionId(null);
  }, []);

  // Verify stored token on startup
  useEffect(() => {
    if (!session) return;
    api.me(session.access_token).catch(() => handleLogout());
  }, [session, handleLogout]);

  const refreshMissions = useCallback(async () => {
    if (!session) return;
    const list = await api.listMissions(session.access_token);
    setMissions(list);
    if (list.length > 0 && !selectedMissionId) {
      setSelectedMissionId(list[0].id);
    }
  }, [session, selectedMissionId]);

  const refreshMissionWorkspace = useCallback(
    async (missionId: string) => {
      if (!session) return;
      const [fList, telList, jobList, detList, sumRes, valList] = await Promise.all([
        api.listFiles(session.access_token, missionId),
        api.getTelemetry(session.access_token, missionId),
        api.listJobs(session.access_token, missionId),
        api.listDetections(session.access_token, missionId),
        api.getDetectionSummary(session.access_token, missionId),
        api.listValidations(session.access_token, missionId),
      ]);
      setFiles(fList);
      setTelemetry(telList);
      setJobs(jobList);
      setDetections(detList);
      setSummary(sumRes);
      setValidations(valList);
    },
    [session]
  );

  useEffect(() => {
    if (!session) return;
    void refreshMissions();
  }, [session, refreshMissions]);

  useEffect(() => {
    if (!session || !selectedMissionId) {
      setFiles([]);
      setTelemetry([]);
      setJobs([]);
      setDetections([]);
      setSummary(null);
      setSelectedDetection(null);
      return;
    }
    void refreshMissionWorkspace(selectedMissionId);
  }, [session, selectedMissionId, refreshMissionWorkspace]);

  const activeJob = jobs[0] || null;
  const activeMission = missions.find((m) => m.id === selectedMissionId) || null;

  // Poll active background job until completion/failure
  useEffect(() => {
    if (!session || !selectedMissionId || !activeJob) return;
    if (activeJob.status !== "queued" && activeJob.status !== "running") return;

    const timer = window.setInterval(() => {
      api
        .getJob(session.access_token, activeJob.id)
        .then((updated) => {
          setJobs((prev) => [updated, ...prev.slice(1)]);
          if (updated.status === "completed" || updated.status === "failed") {
            void refreshMissionWorkspace(selectedMissionId);
            void refreshMissions();
          }
        })
        .catch(() => undefined);
    }, 1200);

    return () => window.clearInterval(timer);
  }, [session, selectedMissionId, activeJob, refreshMissionWorkspace, refreshMissions]);

  const handleLogin = async (e: FormEvent) => {
    e.preventDefault();
    setAuthError(null);
    setAuthBusy(true);
    try {
      const res = await api.login(username, password);
      saveStoredSession(res);
      setSession(res);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setAuthBusy(false);
    }
  };

  const handleDemoLogin = async () => {
    setAuthError(null);
    setAuthBusy(true);
    try {
      const res = await api.demoLogin();
      saveStoredSession(res);
      setSession(res);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Demo login failed");
    } finally {
      setAuthBusy(false);
    }
  };

  if (!session) {
    return (
      <main className="flex min-h-screen items-center justify-center bg-slate-950 p-4">
        <div className="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900 p-6 shadow-2xl">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-cyan-500/40 bg-cyan-500/10 text-cyan-300">
              <Radio className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <h1 className="text-lg font-semibold text-slate-100">
                MEETPU AI <span className="text-cyan-300">(மீட்பு AI)</span>
              </h1>
              <p className="text-xs text-slate-400">Disaster Assessment &amp; Rescue Intelligence</p>
            </div>
          </div>

          {authError && (
            <div role="alert" className="mt-4 rounded-lg border border-rose-500/50 bg-rose-950/60 px-3 py-2 text-xs text-rose-200">
              {authError}
            </div>
          )}

          <form onSubmit={(e) => void handleLogin(e)} className="mt-5 space-y-3 text-xs">
            <div>
              <label htmlFor="login-user" className="block text-slate-300">
                Username
              </label>
              <input
                id="login-user"
                type="text"
                required
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-cyan-400 focus:outline-none"
              />
            </div>
            <div>
              <label htmlFor="login-pass" className="block text-slate-300">
                Password
              </label>
              <input
                id="login-pass"
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-cyan-400 focus:outline-none"
              />
            </div>
            <button
              type="submit"
              disabled={authBusy}
              className="flex w-full items-center justify-center gap-2 rounded-lg bg-cyan-500 py-2.5 text-xs font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
            >
              <Lock className="h-3.5 w-3.5" aria-hidden="true" />
              Sign In
            </button>
          </form>

          {authConfig?.demo_login_enabled && (
            <div className="mt-4 border-t border-slate-800 pt-4">
              <button
                type="button"
                disabled={authBusy}
                onClick={() => void handleDemoLogin()}
                className="flex w-full items-center justify-center gap-2 rounded-lg border border-amber-500/40 bg-amber-500/15 py-2 text-xs font-semibold text-amber-200 hover:bg-amber-500/25 disabled:opacity-50"
              >
                <Shield className="h-3.5 w-3.5" aria-hidden="true" />
                Enter Local Demo Operator Session
              </button>
              <p className="mt-1.5 text-center text-[11px] text-slate-400">
                Enabled via AUTH_DEMO_LOGIN_ENABLED for local evaluation.
              </p>
            </div>
          )}
        </div>
      </main>
    );
  }

  const isOperator = session.role === "operator";

  return (
    <div className="flex min-h-screen flex-col bg-slate-950 text-slate-100">
      <TopBar
        session={session}
        activeMission={activeMission}
        activeJob={activeJob}
        summary={summary}
        activeTab={activeTab}
        onTabChange={setActiveTab}
        onLogout={handleLogout}
      />

      <div className="grid flex-1 grid-cols-1 lg:grid-cols-12">
        <div className="lg:col-span-3 xl:col-span-3">
          <MissionSidebar
            missions={missions}
            selectedMissionId={selectedMissionId}
            files={files}
            isOperator={isOperator}
            busyAction={busyAction}
            errorMsg={errorMsg}
            onSelectMission={(id) => {
              setErrorMsg(null);
              setSelectedMissionId(id);
            }}
            onCreateMission={async (payload) => {
              setErrorMsg(null);
              setBusyAction("create");
              try {
                const created = await api.createMission(session.access_token, payload);
                await refreshMissions();
                setSelectedMissionId(created.id);
              } catch (err) {
                setErrorMsg(err instanceof Error ? err.message : "Failed to create mission");
              } finally {
                setBusyAction(null);
              }
            }}
            onLaunchDemo={async () => {
              setErrorMsg(null);
              setBusyAction("demo");
              try {
                const res = await api.launchDemoMission(session.access_token);
                await refreshMissions();
                setSelectedMissionId(res.mission.id);
                await refreshMissionWorkspace(res.mission.id);
              } catch (err) {
                setErrorMsg(err instanceof Error ? err.message : "Failed to launch demo mission");
              } finally {
                setBusyAction(null);
              }
            }}
            onDeleteMission={async (id) => {
              setErrorMsg(null);
              setBusyAction("delete");
              try {
                await api.deleteMission(session.access_token, id);
                if (selectedMissionId === id) {
                  setSelectedMissionId(null);
                }
                await refreshMissions();
              } catch (err) {
                setErrorMsg(err instanceof Error ? err.message : "Failed to delete mission");
              } finally {
                setBusyAction(null);
              }
            }}
            onUploadFile={async (kind, file) => {
              if (!selectedMissionId) return;
              setErrorMsg(null);
              setBusyAction("upload");
              try {
                await api.uploadFile(session.access_token, selectedMissionId, kind, file);
                await refreshMissionWorkspace(selectedMissionId);
                await refreshMissions();
              } catch (err) {
                setErrorMsg(err instanceof Error ? err.message : "Upload failed validation");
              } finally {
                setBusyAction(null);
              }
            }}
            onStartPipeline={async (opts) => {
              if (!selectedMissionId) return;
              setErrorMsg(null);
              setBusyAction("job");
              try {
                await api.startJob(session.access_token, selectedMissionId, opts);
                await refreshMissionWorkspace(selectedMissionId);
              } catch (err) {
                setErrorMsg(err instanceof Error ? err.message : "Failed to start pipeline");
              } finally {
                setBusyAction(null);
              }
            }}
          />
        </div>

        <main className="flex flex-col gap-4 p-4 lg:col-span-9 xl:col-span-9">
          <ProcessingStepper job={activeJob} />

          {activeTab === "command" && (
            <>
              <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
                <div className={selectedDetection ? "xl:col-span-8" : "xl:col-span-12"}>
                  <CommandMap
                    mission={activeMission}
                    detections={detections}
                    telemetry={telemetry}
                    videoTimeSec={videoTimeSec}
                    selectedDetection={selectedDetection}
                    onSelectDetection={setSelectedDetection}
                    onExportGeoJson={() => {
                      if (activeMission) {
                        void api.downloadAuthorizedBlob(
                          session.access_token,
                          `/api/v1/missions/${activeMission.id}/export/geojson`,
                          `meetpu_${activeMission.id.slice(0, 8)}.geojson`
                        );
                      }
                    }}
                    onExportCsv={() => {
                      if (activeMission) {
                        void api.downloadAuthorizedBlob(
                          session.access_token,
                          `/api/v1/missions/${activeMission.id}/export/csv`,
                          `meetpu_${activeMission.id.slice(0, 8)}.csv`
                        );
                      }
                    }}
                  />
                </div>
                {selectedDetection && (
                  <div className="xl:col-span-4">
                    <DetectionInspector
                      detection={selectedDetection}
                      onClose={() => setSelectedDetection(null)}
                      onJumpToTimestamp={(sec) => setSeekTimestamp(sec)}
                    />
                  </div>
                )}
              </div>

              <VideoReviewPanel
                token={session.access_token}
                files={files}
                summary={summary}
                detections={detections}
                seekTimestamp={seekTimestamp}
                onTimeUpdate={setVideoTimeSec}
                onSelectDetection={setSelectedDetection}
              />
            </>
          )}

          {activeTab === "accuracy" && (
            <GeorefAccuracyPanel
              validations={validations}
              isOperator={isOperator}
              busy={busyAction === "validate"}
              onRunSynthetic={async (params) => {
                setErrorMsg(null);
                setBusyAction("validate");
                try {
                  const res = await api.runSyntheticValidation(session.access_token, {
                    mission_id: selectedMissionId,
                    ...params,
                  });
                  setValidations((prev) => [res, ...prev]);
                } catch (err) {
                  setErrorMsg(err instanceof Error ? err.message : "Validation failed");
                } finally {
                  setBusyAction(null);
                }
              }}
            />
          )}

          {activeTab === "logs" && (
            <section
              aria-label="Pipeline execution logs"
              className="rounded-xl border border-slate-800 bg-slate-900 p-4"
            >
              <h2 className="text-sm font-semibold text-slate-100">
                Real Pipeline Execution Log
              </h2>
              {!activeJob || activeJob.logs_json.length === 0 ? (
                <p className="mt-3 text-xs text-slate-400">
                  No pipeline logs recorded for this mission yet.
                </p>
              ) : (
                <ul className="mt-3 space-y-2 font-mono text-xs">
                  {activeJob.logs_json.map((entry, i) => (
                    <li
                      key={`${entry.timestamp}-${i}`}
                      className="rounded border border-slate-800 bg-slate-950 px-3 py-2"
                    >
                      <span className="text-slate-500">{entry.timestamp}</span>{" "}
                      <span className="rounded bg-cyan-500/15 px-1.5 py-0.5 text-[11px] uppercase text-cyan-300">
                        {entry.stage}
                      </span>{" "}
                      <span className="text-slate-200">{entry.message}</span>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}
        </main>
      </div>
    </div>
  );
}
export default App;
