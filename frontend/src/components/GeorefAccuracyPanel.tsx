import { useState, type FormEvent } from "react";
import { AlertTriangle, CheckCircle2, Compass, Play, ShieldAlert } from "lucide-react";
import type { GeorefValidationRun } from "../types";

interface GeorefAccuracyPanelProps {
  validations: GeorefValidationRun[];
  isOperator: boolean;
  onRunSynthetic: (params: {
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
  }) => Promise<void>;
  busy: boolean;
}

export function GeorefAccuracyPanel({
  validations,
  isOperator,
  onRunSynthetic,
  busy,
}: GeorefAccuracyPanelProps) {
  const [sampleCount, setSampleCount] = useState(200);
  const [altitudeAgl, setAltitudeAgl] = useState(85);
  const [gimbalPitch, setGimbalPitch] = useState(-55);
  const [gnssSigma, setGnssSigma] = useState(1.8);
  const [altSigma, setAltSigma] = useState(1.2);
  const [yawSigma, setYawSigma] = useState(1.5);
  const [pitchSigma, setPitchSigma] = useState(0.7);
  const [pixelSigma, setPixelSigma] = useState(2.5);

  const latest = validations[0] || null;

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    await onRunSynthetic({
      sample_count: sampleCount,
      seed: 42,
      altitude_agl_m: altitudeAgl,
      gimbal_pitch_deg: gimbalPitch,
      gnss_sigma_m: gnssSigma,
      altitude_sigma_m: altSigma,
      yaw_sigma_deg: yawSigma,
      pitch_sigma_deg: pitchSigma,
      roll_sigma_deg: 0.6,
      pixel_sigma_px: pixelSigma,
    });
  };

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
      {/* Configuration Form */}
      <section className="rounded-xl border border-slate-800 bg-slate-900 p-4 lg:col-span-4">
        <h2 className="flex items-center gap-2 text-sm font-semibold text-slate-100">
          <Compass className="h-4 w-4 text-cyan-400" aria-hidden="true" />
          Synthetic Georeferencing Harness
        </h2>
        <p className="mt-1 text-xs leading-relaxed text-slate-400">
          Projects known WGS84 ground targets through Brown-Conrady distortion into UAV pixels,
          injects realistic sensor noise, and back-projects via ENU/ECEF ray-plane intersection.
        </p>

        <form onSubmit={(e) => void handleSubmit(e)} className="mt-4 space-y-3 text-xs">
          <div className="grid grid-cols-2 gap-2.5">
            <div>
              <label htmlFor="val-samples" className="block text-[11px] text-slate-300">
                Sample Poses
              </label>
              <input
                id="val-samples"
                type="number"
                min={20}
                max={2000}
                value={sampleCount}
                onChange={(e) => setSampleCount(Number(e.target.value))}
                className="mt-0.5 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              />
            </div>
            <div>
              <label htmlFor="val-alt" className="block text-[11px] text-slate-300">
                Altitude AGL (m)
              </label>
              <input
                id="val-alt"
                type="number"
                min={15}
                max={500}
                value={altitudeAgl}
                onChange={(e) => setAltitudeAgl(Number(e.target.value))}
                className="mt-0.5 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              />
            </div>
            <div>
              <label htmlFor="val-pitch" className="block text-[11px] text-slate-300">
                Gimbal Pitch (deg)
              </label>
              <input
                id="val-pitch"
                type="number"
                min={-90}
                max={-15}
                value={gimbalPitch}
                onChange={(e) => setGimbalPitch(Number(e.target.value))}
                className="mt-0.5 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              />
            </div>
            <div>
              <label htmlFor="val-gnss" className="block text-[11px] text-slate-300">
                GNSS Noise σ (m)
              </label>
              <input
                id="val-gnss"
                type="number"
                step={0.1}
                min={0}
                max={25}
                value={gnssSigma}
                onChange={(e) => setGnssSigma(Number(e.target.value))}
                className="mt-0.5 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              />
            </div>
            <div>
              <label htmlFor="val-alt-sig" className="block text-[11px] text-slate-300">
                Altitude Noise σ (m)
              </label>
              <input
                id="val-alt-sig"
                type="number"
                step={0.1}
                min={0}
                max={20}
                value={altSigma}
                onChange={(e) => setAltSigma(Number(e.target.value))}
                className="mt-0.5 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              />
            </div>
            <div>
              <label htmlFor="val-yaw-sig" className="block text-[11px] text-slate-300">
                Yaw Noise σ (deg)
              </label>
              <input
                id="val-yaw-sig"
                type="number"
                step={0.1}
                min={0}
                max={15}
                value={yawSigma}
                onChange={(e) => setYawSigma(Number(e.target.value))}
                className="mt-0.5 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              />
            </div>
            <div>
              <label htmlFor="val-pitch-sig" className="block text-[11px] text-slate-300">
                Pitch Noise σ (deg)
              </label>
              <input
                id="val-pitch-sig"
                type="number"
                step={0.1}
                min={0}
                max={10}
                value={pitchSigma}
                onChange={(e) => setPitchSigma(Number(e.target.value))}
                className="mt-0.5 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              />
            </div>
            <div>
              <label htmlFor="val-px-sig" className="block text-[11px] text-slate-300">
                Pixel Noise σ (px)
              </label>
              <input
                id="val-px-sig"
                type="number"
                step={0.5}
                min={0}
                max={25}
                value={pixelSigma}
                onChange={(e) => setPixelSigma(Number(e.target.value))}
                className="mt-0.5 w-full rounded border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={!isOperator || busy}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-cyan-500 px-3 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-300"
          >
            <Play className="h-3.5 w-3.5" aria-hidden="true" />
            {busy ? "Running Simulation..." : "Run Synthetic Accuracy Validation"}
          </button>
        </form>
      </section>

      {/* Validation Metrics & Sensitivity Breakdown */}
      <section className="space-y-4 rounded-xl border border-slate-800 bg-slate-900 p-4 lg:col-span-8">
        {!latest ? (
          <div className="flex h-full min-h-[260px] items-center justify-center text-xs text-slate-400">
            Run the synthetic validation harness to measure mean, median, P95, and max error against the 10 m target.
          </div>
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
              <div>
                <h3 className="text-sm font-semibold text-slate-100">
                  Latest Measured Run ({latest.run_type.toUpperCase()} · {latest.sample_count} samples)
                </h3>
                <p className="mt-0.5 text-[11px] text-slate-400">{latest.target_scope_note}</p>
              </div>
              {latest.meets_10m_target ? (
                <span className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/50 bg-emerald-500/15 px-3 py-1 text-xs font-semibold text-emerald-200">
                  <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                  MEETS ≤ 10 m TARGET (on this synthetic dataset)
                </span>
              ) : (
                <span className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/50 bg-rose-500/15 px-3 py-1 text-xs font-semibold text-rose-200">
                  <AlertTriangle className="h-4 w-4" aria-hidden="true" />
                  EXCEEDS 10 m TARGET ({latest.mean_error_m.toFixed(2)} m)
                </span>
              )}
            </div>

            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
                <div className="text-[11px] text-slate-400">Mean Error</div>
                <div className="mt-1 font-mono text-xl font-bold text-cyan-300">
                  {latest.mean_error_m.toFixed(2)} m
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
                <div className="text-[11px] text-slate-400">Median Error</div>
                <div className="mt-1 font-mono text-xl font-bold text-slate-100">
                  {latest.median_error_m.toFixed(2)} m
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
                <div className="text-[11px] text-slate-400">95th Percentile</div>
                <div className="mt-1 font-mono text-xl font-bold text-amber-300">
                  {latest.p95_error_m.toFixed(2)} m
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-slate-950 p-3">
                <div className="text-[11px] text-slate-400">Max Error</div>
                <div className="mt-1 font-mono text-xl font-bold text-rose-300">
                  {latest.max_error_m.toFixed(2)} m
                </div>
              </div>
            </div>

            {latest.details_json?.noiseless_roundtrip_max_error_m !== undefined && (
              <div className="rounded-lg border border-slate-800 bg-slate-950/80 px-3 py-2 text-xs text-slate-300">
                Noiseless forward-backward mathematical round-trip max residual:{" "}
                <strong className="font-mono text-emerald-300">
                  {latest.details_json.noiseless_roundtrip_max_error_m} m
                </strong>
              </div>
            )}

            {latest.dominant_error_sources_json.length > 0 && (
              <div>
                <h4 className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-slate-200">
                  <ShieldAlert className="h-3.5 w-3.5 text-amber-400" aria-hidden="true" />
                  Measured Single-Factor Error Sensitivity (Ranked)
                </h4>
                <div className="overflow-x-auto rounded-lg border border-slate-800">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-slate-950 text-slate-400">
                      <tr>
                        <th className="px-3 py-2">Error Source</th>
                        <th className="px-3 py-2">Perturbation</th>
                        <th className="px-3 py-2">Isolated Mean Error</th>
                        <th className="px-3 py-2">Isolated P95 Error</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800">
                      {latest.dominant_error_sources_json.map((src) => (
                        <tr key={src.source} className="hover:bg-slate-950/60">
                          <td className="px-3 py-2 font-medium text-slate-200">{src.source}</td>
                          <td className="px-3 py-2 font-mono text-slate-400">{src.perturbation}</td>
                          <td className="px-3 py-2 font-mono text-cyan-300">
                            {src.isolated_mean_error_m.toFixed(3)} m
                          </td>
                          <td className="px-3 py-2 font-mono text-amber-300">
                            {src.isolated_p95_error_m.toFixed(3)} m
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </>
        )}
      </section>
    </div>
  );
}
