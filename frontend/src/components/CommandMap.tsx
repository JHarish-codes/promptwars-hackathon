import { useEffect, useMemo, useRef, useState } from "react";
import { Download, Layers, MapPin, Minus, Navigation, Plus, RotateCcw, Search, WifiOff } from "lucide-react";
import type { Detection, Mission, TelemetryPoint } from "../types";

interface CommandMapProps {
  mission: Mission | null;
  detections: Detection[];
  telemetry: TelemetryPoint[];
  videoTimeSec: number;
  selectedDetection: Detection | null;
  onSelectDetection: (det: Detection) => void;
  onExportGeoJson: () => void;
  onExportCsv: () => void;
}

const CLASS_COLORS: Record<string, string> = {
  person: "#f59e0b",
  boat: "#10b981",
  car: "#38bdf8",
  truck: "#60a5fa",
  bus: "#c084fc",
  motorcycle: "#a3e635",
  bicycle: "#2dd4bf",
};

const TILE_SIZE = 256;

function lonToWorldX(lon: number, zoom: number): number {
  return ((lon + 180) / 360) * TILE_SIZE * Math.pow(2, zoom);
}

function latToWorldY(lat: number, zoom: number): number {
  const sinLat = Math.sin((Math.max(-85.0511, Math.min(85.0511, lat)) * Math.PI) / 180);
  const yNorm = 0.5 - Math.log((1 + sinLat) / (1 - sinLat)) / (4 * Math.PI);
  return yNorm * TILE_SIZE * Math.pow(2, zoom);
}

function worldXToLon(x: number, zoom: number): number {
  return (x / (TILE_SIZE * Math.pow(2, zoom))) * 360 - 180;
}

function worldYToLat(y: number, zoom: number): number {
  const n = Math.PI - (2 * Math.PI * y) / (TILE_SIZE * Math.pow(2, zoom));
  return (180 / Math.PI) * Math.atan(0.5 * (Math.exp(n) - Math.exp(-n)));
}

function interpolateDronePose(
  points: TelemetryPoint[],
  targetSec: number
): { lat: number; lon: number; alt: number | null; yaw: number } | null {
  const valid = points.filter((p) => p.latitude !== null && p.longitude !== null);
  if (valid.length === 0) return null;
  if (targetSec <= valid[0].timestamp_sec) {
    const p = valid[0];
    return {
      lat: p.latitude!,
      lon: p.longitude!,
      alt: p.altitude_m,
      yaw: p.gimbal_yaw_deg ?? p.yaw_deg ?? 0,
    };
  }
  if (targetSec >= valid[valid.length - 1].timestamp_sec) {
    const p = valid[valid.length - 1];
    return {
      lat: p.latitude!,
      lon: p.longitude!,
      alt: p.altitude_m,
      yaw: p.gimbal_yaw_deg ?? p.yaw_deg ?? 0,
    };
  }
  for (let i = 0; i < valid.length - 1; i++) {
    const a = valid[i];
    const b = valid[i + 1];
    if (a.timestamp_sec <= targetSec && targetSec <= b.timestamp_sec) {
      const dt = Math.max(1e-6, b.timestamp_sec - a.timestamp_sec);
      const alpha = (targetSec - a.timestamp_sec) / dt;
      return {
        lat: a.latitude! + (b.latitude! - a.latitude!) * alpha,
        lon: a.longitude! + (b.longitude! - a.longitude!) * alpha,
        alt:
          a.altitude_m !== null && b.altitude_m !== null
            ? a.altitude_m + (b.altitude_m - a.altitude_m) * alpha
            : a.altitude_m,
        yaw: a.gimbal_yaw_deg ?? a.yaw_deg ?? 0,
      };
    }
  }
  return null;
}

type BaseMapStyle = "dark" | "osm" | "satellite" | "grid";

export function CommandMap({
  mission,
  detections,
  telemetry,
  videoTimeSec,
  selectedDetection,
  onSelectDetection,
  onExportGeoJson,
  onExportCsv,
}: CommandMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [size, setSize] = useState({ width: 800, height: 420 });
  const [center, setCenter] = useState<{ lat: number; lon: number }>({ lat: 13.0068, lon: 80.257 });
  const [zoom, setZoom] = useState<number>(17);
  const [dragStart, setDragStart] = useState<{ x: number; y: number; lat: number; lon: number } | null>(null);

  const [classFilter, setClassFilter] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [showDetections, setShowDetections] = useState(true);
  const [showFlightTrack, setShowFlightTrack] = useState(true);
  const [showDroneCursor, setShowDroneCursor] = useState(true);
  const [clusterPoints, setClusterPoints] = useState(false);
  const [baseStyle, setBaseStyle] = useState<BaseMapStyle>("dark");
  const [failedTiles, setFailedTiles] = useState<Record<string, boolean>>({});
  const [loadedTileCount, setLoadedTileCount] = useState(0);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const update = () => {
      setSize({ width: Math.max(300, el.clientWidth), height: Math.max(300, el.clientHeight) });
    };
    update();
    const obs = new ResizeObserver(update);
    obs.observe(el);
    return () => obs.disconnect();
  }, []);

  // Non-passive wheel zoom listener
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      setZoom((z) => Math.max(3, Math.min(20, z + (e.deltaY < 0 ? 1 : -1))));
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, []);

  const availableClasses = useMemo(
    () => Array.from(new Set(detections.map((d) => d.object_class))).sort(),
    [detections]
  );

  const filteredDetections = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return detections.filter((d) => {
      if (classFilter !== "all" && d.object_class !== classFilter) return false;
      if (statusFilter !== "all" && d.georeferencing_status !== statusFilter) return false;
      if (q) {
        const hay = `${d.object_class} #${d.track_id ?? ""} ${d.georeferencing_note ?? ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [detections, classFilter, statusFilter, searchQuery]);

  const plottableDetections = useMemo(
    () =>
      filteredDetections.filter(
        (d) => d.latitude !== null && d.longitude !== null && d.georeferencing_status !== "ungeoreferenced"
      ),
    [filteredDetections]
  );

  const ungeorefCount = useMemo(
    () => filteredDetections.filter((d) => d.georeferencing_status === "ungeoreferenced").length,
    [filteredDetections]
  );

  const recenter = () => {
    const pts: Array<{ lat: number; lon: number }> = [];
    for (const p of telemetry) {
      if (p.latitude !== null && p.longitude !== null) pts.push({ lat: p.latitude, lon: p.longitude });
    }
    for (const d of plottableDetections) {
      pts.push({ lat: d.latitude!, lon: d.longitude! });
    }
    if (pts.length > 0) {
      const avgLat = pts.reduce((s, p) => s + p.lat, 0) / pts.length;
      const avgLon = pts.reduce((s, p) => s + p.lon, 0) / pts.length;
      setCenter({ lat: avgLat, lon: avgLon });
      setZoom(17);
    } else if (
      mission?.center_lat !== null &&
      mission?.center_lat !== undefined &&
      mission?.center_lon !== null &&
      mission?.center_lon !== undefined
    ) {
      setCenter({ lat: mission.center_lat, lon: mission.center_lon });
      setZoom(16);
    }
  };

  useEffect(() => {
    recenter();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mission?.id, telemetry.length, plottableDetections.length]);

  const centerWorldX = lonToWorldX(center.lon, zoom);
  const centerWorldY = latToWorldY(center.lat, zoom);
  const topLeftX = centerWorldX - size.width / 2;
  const topLeftY = centerWorldY - size.height / 2;

  const project = (lat: number, lon: number) => ({
    x: lonToWorldX(lon, zoom) - topLeftX,
    y: latToWorldY(lat, zoom) - topLeftY,
  });

  // Compute visible Web Mercator tiles
  const maxTile = Math.pow(2, zoom);
  const minTx = Math.floor(topLeftX / TILE_SIZE);
  const maxTx = Math.floor((topLeftX + size.width) / TILE_SIZE);
  const minTy = Math.max(0, Math.floor(topLeftY / TILE_SIZE));
  const maxTy = Math.min(maxTile - 1, Math.floor((topLeftY + size.height) / TILE_SIZE));

  const tiles: Array<{ key: string; url: string; left: number; top: number }> = [];
  if (baseStyle !== "grid") {
    for (let tx = minTx; tx <= maxTx; tx++) {
      for (let ty = minTy; ty <= maxTy; ty++) {
        const wrappedTx = ((tx % maxTile) + maxTile) % maxTile;
        const sub = ["a", "b", "c"][Math.abs(wrappedTx + ty) % 3];
        const url =
          baseStyle === "dark"
            ? `https://${sub}.basemaps.cartocdn.com/dark_all/${zoom}/${wrappedTx}/${ty}.png`
            : baseStyle === "osm"
              ? `https://tile.openstreetmap.org/${zoom}/${wrappedTx}/${ty}.png`
              : `https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/${zoom}/${ty}/${wrappedTx}`;
        tiles.push({
          key: `${baseStyle}-${zoom}-${wrappedTx}-${ty}`,
          url,
          left: tx * TILE_SIZE - topLeftX,
          top: ty * TILE_SIZE - topLeftY,
        });
      }
    }
  }

  // Dynamic WGS84 graticule lines for crisp spatial reference even offline
  const minLat = worldYToLat(topLeftY + size.height, zoom);
  const maxLat = worldYToLat(topLeftY, zoom);
  const minLon = worldXToLon(topLeftX, zoom);
  const maxLon = worldXToLon(topLeftX + size.width, zoom);
  const spanLat = Math.max(1e-5, maxLat - minLat);
  const rawStep = spanLat / 4;
  const pow10 = Math.pow(10, Math.floor(Math.log10(rawStep)));
  const gridStep = rawStep / pow10 >= 5 ? 5 * pow10 : rawStep / pow10 >= 2 ? 2 * pow10 : pow10;

  const latLines: Array<{ val: number; y: number }> = [];
  for (let lat = Math.ceil(minLat / gridStep) * gridStep; lat <= maxLat; lat += gridStep) {
    latLines.push({ val: lat, y: latToWorldY(lat, zoom) - topLeftY });
  }
  const lonLines: Array<{ val: number; x: number }> = [];
  for (let lon = Math.ceil(minLon / gridStep) * gridStep; lon <= maxLon; lon += gridStep) {
    lonLines.push({ val: lon, x: lonToWorldX(lon, zoom) - topLeftX });
  }

  // Dynamic meters scale bar
  const metersPerPx = (156543.03392 * Math.cos((center.lat * Math.PI) / 180)) / Math.pow(2, zoom);
  const targetMeters = metersPerPx * 90;
  const niceOptions = [5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000, 10000, 50000];
  const scaleMeters = niceOptions.find((m) => m >= targetMeters) ?? 50000;
  const scalePx = Math.max(24, Math.min(160, scaleMeters / metersPerPx));

  const trackPointsSvg = useMemo(() => {
    if (!showFlightTrack) return "";
    return telemetry
      .filter((p) => p.latitude !== null && p.longitude !== null)
      .map((p) => {
        const pt = project(p.latitude!, p.longitude!);
        return `${pt.x.toFixed(1)},${pt.y.toFixed(1)}`;
      })
      .join(" ");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [telemetry, showFlightTrack, center.lat, center.lon, zoom, size.width, size.height]);

  const clusteredOrRaw = useMemo(() => {
    if (!showDetections) {
      return {
        singles: [] as Detection[],
        clusters: [] as Array<{ lat: number; lon: number; items: Detection[] }>,
      };
    }
    if (!clusterPoints || plottableDetections.length <= 1) {
      return { singles: plottableDetections, clusters: [] };
    }
    const buckets = new Map<string, Detection[]>();
    for (const d of plottableDetections) {
      const pt = project(d.latitude!, d.longitude!);
      const key = `${Math.floor(pt.x / 32)}_${Math.floor(pt.y / 32)}`;
      const arr = buckets.get(key) || [];
      arr.push(d);
      buckets.set(key, arr);
    }
    const singles: Detection[] = [];
    const clusters: Array<{ lat: number; lon: number; items: Detection[] }> = [];
    for (const group of buckets.values()) {
      if (group.length === 1) {
        singles.push(group[0]);
      } else {
        clusters.push({
          lat: group.reduce((s, d) => s + d.latitude!, 0) / group.length,
          lon: group.reduce((s, d) => s + d.longitude!, 0) / group.length,
          items: group,
        });
      }
    }
    return { singles, clusters };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [showDetections, clusterPoints, plottableDetections, center.lat, center.lon, zoom, size.width, size.height]);

  const dronePose = showDroneCursor ? interpolateDronePose(telemetry, videoTimeSec) : null;
  const dronePx = dronePose ? project(dronePose.lat, dronePose.lon) : null;
  const missionCenterPx =
    mission?.center_lat !== null &&
    mission?.center_lat !== undefined &&
    mission?.center_lon !== null &&
    mission?.center_lon !== undefined
      ? project(mission.center_lat, mission.center_lon)
      : null;

  const allTilesFailed = baseStyle !== "grid" && tiles.length > 0 && loadedTileCount === 0 && tiles.every((t) => failedTiles[t.key]);

  return (
    <section
      aria-label="Geospatial command map"
      className="flex flex-col overflow-hidden rounded-xl border border-slate-800 bg-slate-900"
    >
      {/* Controls Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 bg-slate-900/95 px-3 py-2 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 font-semibold text-slate-100">
            <MapPin className="h-4 w-4 text-cyan-400" aria-hidden="true" />
            Geospatial Command Map
          </span>

          <div className="relative">
            <label htmlFor="map-search" className="sr-only">
              Search detections
            </label>
            <Search className="pointer-events-none absolute left-2 top-1.5 h-3.5 w-3.5 text-slate-400" aria-hidden="true" />
            <input
              id="map-search"
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Filter class or #track..."
              className="w-40 rounded border border-slate-700 bg-slate-950 py-1 pl-7 pr-2 text-xs text-slate-100 placeholder:text-slate-500 focus:border-cyan-400 focus:outline-none"
            />
          </div>

          <label htmlFor="class-filter" className="sr-only">
            Filter by object class
          </label>
          <select
            id="class-filter"
            value={classFilter}
            onChange={(e) => setClassFilter(e.target.value)}
            className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-100"
          >
            <option value="all">All Classes</option>
            {availableClasses.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>

          <label htmlFor="georef-filter" className="sr-only">
            Filter by georeferencing status
          </label>
          <select
            id="georef-filter"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-100"
          >
            <option value="all">All Georef Statuses</option>
            <option value="georeferenced">Georeferenced Only</option>
            <option value="approximate">Approximate Only</option>
            <option value="ungeoreferenced">Ungeoreferenced Only</option>
          </select>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={!mission || plottableDetections.length === 0}
            onClick={onExportGeoJson}
            className="inline-flex items-center gap-1 rounded border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-1 text-xs font-medium text-emerald-200 hover:bg-emerald-500/25 disabled:opacity-40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            GeoJSON
          </button>
          <button
            type="button"
            disabled={!mission || detections.length === 0}
            onClick={onExportCsv}
            className="inline-flex items-center gap-1 rounded border border-cyan-500/40 bg-cyan-500/15 px-2.5 py-1 text-xs font-medium text-cyan-200 hover:bg-cyan-500/25 disabled:opacity-40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400"
          >
            <Download className="h-3.5 w-3.5" aria-hidden="true" />
            CSV
          </button>
        </div>
      </div>

      {/* Layer toggles */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800/80 bg-slate-950/60 px-3 py-1.5 text-[11px] text-slate-300">
        <div className="flex flex-wrap items-center gap-3">
          <span className="inline-flex items-center gap-1 text-slate-400">
            <Layers className="h-3.5 w-3.5" aria-hidden="true" />
            Layers:
          </span>
          <label className="inline-flex items-center gap-1.5">
            <input type="checkbox" checked={showDetections} onChange={(e) => setShowDetections(e.target.checked)} />
            Detections ({plottableDetections.length})
          </label>
          <label className="inline-flex items-center gap-1.5">
            <input type="checkbox" checked={showFlightTrack} onChange={(e) => setShowFlightTrack(e.target.checked)} />
            UAV Track
          </label>
          <label className="inline-flex items-center gap-1.5">
            <input type="checkbox" checked={showDroneCursor} onChange={(e) => setShowDroneCursor(e.target.checked)} />
            Synced Drone Cursor
          </label>
          <label className="inline-flex items-center gap-1.5">
            <input type="checkbox" checked={clusterPoints} onChange={(e) => setClusterPoints(e.target.checked)} />
            Cluster Nearby
          </label>
        </div>

        <div className="flex items-center gap-2">
          {ungeorefCount > 0 && (
            <span className="rounded border border-rose-500/40 bg-rose-500/10 px-2 py-0.5 text-rose-200">
              {ungeorefCount} ungeoreferenced omitted from map
            </span>
          )}
          <label htmlFor="basemap-select" className="sr-only">
            Base map layer
          </label>
          <select
            id="basemap-select"
            value={baseStyle}
            onChange={(e) => {
              setLoadedTileCount(0);
              setFailedTiles({});
              setBaseStyle(e.target.value as BaseMapStyle);
            }}
            className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-[11px] text-slate-200"
          >
            <option value="dark">Basemap: Dark Command (CARTO)</option>
            <option value="osm">Basemap: OpenStreetMap</option>
            <option value="satellite">Basemap: Esri Satellite</option>
            <option value="grid">Basemap: Offline WGS84 Grid</option>
          </select>
        </div>
      </div>

      {/* Interactive Web Mercator Slippy Map */}
      <div
        ref={containerRef}
        onMouseDown={(e) =>
          setDragStart({ x: e.clientX, y: e.clientY, lat: center.lat, lon: center.lon })
        }
        onMouseMove={(e) => {
          if (!dragStart) return;
          const dx = e.clientX - dragStart.x;
          const dy = e.clientY - dragStart.y;
          const startX = lonToWorldX(dragStart.lon, zoom) - dx;
          const startY = latToWorldY(dragStart.lat, zoom) - dy;
          const newLon = worldXToLon(startX, zoom);
          const newLat = worldYToLat(startY, zoom);
          setCenter({ lat: Math.max(-85, Math.min(85, newLat)), lon: newLon });
        }}
        onMouseUp={() => setDragStart(null)}
        onMouseLeave={() => setDragStart(null)}
        className="relative h-[420px] w-full cursor-grab overflow-hidden bg-[#070d1a] select-none active:cursor-grabbing"
      >
        {/* Slippy Map Tiles (when network available) */}
        {tiles.map((t) =>
          failedTiles[t.key] ? null : (
            <img
              key={t.key}
              src={t.url}
              alt=""
              draggable={false}
              onLoad={() => setLoadedTileCount((c) => c + 1)}
              onError={() => setFailedTiles((prev) => ({ ...prev, [t.key]: true }))}
              style={{
                position: "absolute",
                left: t.left,
                top: t.top,
                width: TILE_SIZE,
                height: TILE_SIZE,
              }}
              className="pointer-events-none opacity-95"
            />
          )
        )}

        {/* Dynamic WGS84 Coordinate Graticule & UAV Track SVG */}
        <svg className="pointer-events-none absolute inset-0 h-full w-full">
          {latLines.map((ln) => (
            <g key={`lat-${ln.val.toFixed(6)}`}>
              <line
                x1={0}
                y1={ln.y}
                x2={size.width}
                y2={ln.y}
                stroke="#1e293b"
                strokeWidth={1}
                strokeDasharray="3 3"
              />
              <text x={8} y={Math.max(12, ln.y - 4)} fill="#64748b" fontSize={10} fontFamily="monospace">
                {ln.val.toFixed(4)}°
              </text>
            </g>
          ))}
          {lonLines.map((ln) => (
            <g key={`lon-${ln.val.toFixed(6)}`}>
              <line
                x1={ln.x}
                y1={0}
                x2={ln.x}
                y2={size.height}
                stroke="#1e293b"
                strokeWidth={1}
                strokeDasharray="3 3"
              />
              <text x={ln.x + 4} y={14} fill="#64748b" fontSize={10} fontFamily="monospace">
                {ln.val.toFixed(4)}°
              </text>
            </g>
          ))}
          {trackPointsSvg && (
            <polyline
              points={trackPointsSvg}
              fill="none"
              stroke="#22d3ee"
              strokeWidth={2.5}
              strokeDasharray="6 4"
              strokeOpacity={0.9}
            />
          )}
        </svg>

        {/* Offline / empty state tactical badge */}
        {(allTilesFailed || baseStyle === "grid") && (
          <div className="pointer-events-none absolute left-3 top-6 z-30 inline-flex items-center gap-1.5 rounded border border-amber-500/40 bg-slate-950/90 px-2.5 py-1 text-[11px] text-amber-200">
            <WifiOff className="h-3.5 w-3.5" aria-hidden="true" />
            {baseStyle === "grid"
              ? "Offline WGS84 Tactical Grid active"
              : "External map tiles offline — WGS84 tactical coordinate grid active"}
          </div>
        )}

        {/* Mission Center Pin when mission has coordinates */}
        {missionCenterPx && (
          <div
            style={{ left: missionCenterPx.x, top: missionCenterPx.y }}
            title={`Mission Datum: ${mission?.location_name ?? ""}`}
            className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-1/2"
          >
            <div className="h-5 w-5 rounded-full border border-cyan-400/60 bg-cyan-500/15" />
          </div>
        )}

        {/* Detection Markers */}
        {clusteredOrRaw.singles.map((det) => {
          const pt = project(det.latitude!, det.longitude!);
          const color = CLASS_COLORS[det.object_class] || "#94a3b8";
          const isSelected = selectedDetection?.id === det.id;
          const isApprox = det.georeferencing_status === "approximate";
          return (
            <button
              key={det.id}
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onSelectDetection(det);
              }}
              aria-label={`${det.object_class} ${det.track_id ? `#${det.track_id}` : ""} at ${det.latitude!.toFixed(5)}, ${det.longitude!.toFixed(5)}`}
              title={`${det.object_class} ${det.track_id ? `#${det.track_id}` : ""} (${(det.confidence * 100).toFixed(0)}%)`}
              style={{
                left: pt.x,
                top: pt.y,
                backgroundColor: color,
                borderColor: isSelected ? "#ffffff" : "#020617",
                borderStyle: isApprox ? "dashed" : "solid",
              }}
              className={`absolute -translate-x-1/2 -translate-y-1/2 rounded-full border-2 transition-transform hover:scale-125 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white ${
                isSelected ? "z-30 h-5 w-5 ring-2 ring-cyan-300" : "z-20 h-3.5 w-3.5"
              }`}
            />
          );
        })}

        {/* Cluster Bubbles */}
        {clusteredOrRaw.clusters.map((cl, idx) => {
          const pt = project(cl.lat, cl.lon);
          const hasPerson = cl.items.some((i) => i.object_class === "person");
          return (
            <button
              key={`cl-${idx}`}
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onSelectDetection(cl.items[0]);
              }}
              style={{ left: pt.x, top: pt.y }}
              className={`absolute z-20 flex h-7 w-7 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full border-2 border-white text-[11px] font-bold text-slate-950 shadow-lg ${
                hasPerson ? "bg-amber-400" : "bg-sky-400"
              }`}
            >
              {cl.items.length}
            </button>
          );
        })}

        {/* Live Synced Drone Cursor */}
        {dronePx && dronePose && (
          <div
            style={{
              left: dronePx.x,
              top: dronePx.y,
              transform: `translate(-50%, -50%) rotate(${dronePose.yaw.toFixed(1)}deg)`,
            }}
            title={`UAV @ t=${videoTimeSec.toFixed(1)}s`}
            className="pointer-events-none absolute z-30"
          >
            <svg viewBox="0 0 24 24" width="24" height="24" fill="#22d3ee" stroke="#020617" strokeWidth="1.8">
              <polygon points="12,2 20,20 12,15 4,20" />
            </svg>
          </div>
        )}

        {/* Zoom & Center Controls */}
        <div className="absolute right-3 top-3 z-40 flex flex-col gap-1">
          <button
            type="button"
            aria-label="Zoom in"
            onClick={() => setZoom((z) => Math.min(20, z + 1))}
            className="rounded border border-slate-700 bg-slate-900/95 p-1.5 text-slate-200 hover:bg-slate-800"
          >
            <Plus className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
          <button
            type="button"
            aria-label="Zoom out"
            onClick={() => setZoom((z) => Math.max(3, z - 1))}
            className="rounded border border-slate-700 bg-slate-900/95 p-1.5 text-slate-200 hover:bg-slate-800"
          >
            <Minus className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
          <button
            type="button"
            aria-label="Recenter map"
            onClick={recenter}
            className="rounded border border-slate-700 bg-slate-900/95 p-1.5 text-slate-200 hover:bg-slate-800"
          >
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>

        {/* Scale Bar + Coordinates Status */}
        <div className="absolute right-3 bottom-3 z-40 flex flex-col items-end gap-1">
          <div className="rounded border border-slate-700 bg-slate-950/90 px-2 py-1 text-[10px] text-slate-200">
            <div className="mb-0.5 text-right font-mono">
              {scaleMeters >= 1000 ? `${scaleMeters / 1000} km` : `${scaleMeters} m`}
            </div>
            <div style={{ width: scalePx }} className="h-1 border-x border-b border-cyan-400" />
          </div>
          <div className="rounded border border-slate-700 bg-slate-950/90 px-2 py-1 font-mono text-[10px] text-slate-300">
            {center.lat.toFixed(5)}, {center.lon.toFixed(5)} · Z{zoom}
          </div>
        </div>

        {/* Accessible Legend */}
        <div className="absolute bottom-3 left-3 z-40 rounded-lg border border-slate-700 bg-slate-950/90 px-2.5 py-2 text-[11px] text-slate-200 backdrop-blur">
          <div className="mb-1 flex items-center gap-1 font-semibold text-slate-300">
            <Navigation className="h-3 w-3 text-cyan-400" aria-hidden="true" />
            Legend
          </div>
          <div className="grid grid-cols-2 gap-x-3 gap-y-1">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full bg-amber-400" /> Person
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full bg-emerald-400" /> Boat
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full bg-sky-400" /> Car / Truck
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-2.5 rounded-full bg-purple-400" /> Bus
            </span>
            <span className="col-span-2 text-[10px] text-slate-400">
              Solid border: Georeferenced · Dashed: Approximate
            </span>
          </div>
        </div>
      </div>
    </section>
  );
}
