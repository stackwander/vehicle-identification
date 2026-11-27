"use client";

import {
  CalendarDays, ChevronLeft, ChevronRight, CircleAlert, Clock3, Cpu, Focus, LogIn, LogOut,
  Maximize, Pause, Play, RotateCcw, ScanLine, Search, SlidersHorizontal, Truck, Video, X,
  type LucideIcon,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import {
  API, formatDate, formatShortDate, formatTime, post, timecode,
  type Action, type Filter, type Snapshot, type Source, type Status, type Visit,
} from "./api";
import { SourceDialog } from "./source-dialog";

const filters: { value: Filter; label: string }[] = [
  { value: "all", label: "All vehicles" },
  { value: "in", label: "On premises" },
  { value: "out", label: "Departed" },
];

function Metric({ label, value, icon: Icon, color }: {
  label: string; value: number | undefined; icon: LucideIcon; color: string;
}) {
  return (
    <div className="metric">
      <span className={`metric-icon ${color}`}><Icon size={19} strokeWidth={1.85} /></span>
      <div>
        <div className="metric-number">{value ?? "–"}</div>
        <div className="metric-label">{label}</div>
      </div>
    </div>
  );
}

function StatusPill({ value }: { value: Status }) {
  return <span className={`status-pill ${value}`}><span aria-hidden="true" />{value === "in" ? "In" : "Out"}</span>;
}

function VisitTime({ value, now }: { value: string | null; now: Date | null }) {
  if (!value) return <span className="missing">—</span>;
  const date = new Date(value);
  const older = now && date.toDateString() !== now.toDateString();
  return <time dateTime={value} title={date.toLocaleString()}>{formatTime(value)}{older && <small>{formatShortDate(value)}</small>}</time>;
}

interface LogProps {
  snapshot: Snapshot | null;
  filter: Filter;
  setFilter: (value: Filter) => void;
  query: string;
  setQuery: (value: string) => void;
  setPage: (value: number) => void;
  selected: number | null;
  setSelected: (value: number | null) => void;
  now: Date | null;
}

function VisitLog({ snapshot, filter, setFilter, query, setQuery, setPage, selected, setSelected, now }: LogProps) {
  const rows = snapshot?.visits ?? [];
  const page = snapshot?.page ?? 1;
  const total = snapshot?.total ?? 0;
  const from = total ? (page - 1) * (snapshot?.page_size ?? 7) + 1 : 0;
  return (
    <section className="panel visit-log" aria-labelledby="log-heading">
      <div className="panel-heading log-heading">
        <div>
          <h2 id="log-heading">Vehicle log</h2>
          <p>{snapshot?.source.kind === "camera" ? "Gate arrivals and departures" : snapshot?.source.kind === "demo" ? "Sample visit history" : "Visits for this playback"}</p>
        </div>
        <label className="search-box">
          <Search size={16} />
          <input aria-label="Search vehicle ID" placeholder="Search vehicle ID" value={query} maxLength={64}
            onChange={(event) => { setQuery(event.target.value); setPage(1); }} />
          {query && <button className="search-clear" type="button" aria-label="Clear search"
            onClick={() => { setQuery(""); setPage(1); }}><X size={14} /></button>}
        </label>
      </div>
      <div className="filter-row" role="group" aria-label="Filter visits by status">
        {filters.map(({ value, label }) => (
          <button onClick={() => { setFilter(value); setPage(1); }} aria-pressed={filter === value} key={value}>{label}</button>
        ))}
      </div>
      <div className="table-scroll">
        <table>
          <thead>
            <tr><th scope="col">Vehicle ID</th><th scope="col">Time in</th><th scope="col">Time out</th><th scope="col">Status</th></tr>
          </thead>
          <tbody>
            {rows.map((visit) => {
              const active = visit.id === (selected ?? snapshot?.latest?.id);
              return (
                <tr key={visit.id} className={active ? "selected-row" : ""} onClick={() => setSelected(visit.id)}>
                  <th scope="row">
                    <button className="vehicle-id" type="button" aria-pressed={active} aria-label={`Show plate for ${visit.vehicle_id}`}>
                      <span className="vehicle-icon"><Truck size={16} strokeWidth={1.8} /></span>
                      <span>{visit.vehicle_id}{!visit.plate && <small>Plate unreadable</small>}</span>
                    </button>
                  </th>
                  <td><VisitTime value={visit.time_in} now={now} /></td>
                  <td><VisitTime value={visit.time_out} now={now} /></td>
                  <td><StatusPill value={visit.status} /></td>
                </tr>
              );
            })}
            {!rows.length && (
              <tr className="empty-row"><td colSpan={4}>
                <Truck size={25} strokeWidth={1.5} />
                <strong>{snapshot ? "No visits to show" : "Waiting for the local engine"}</strong>
                {snapshot && <span>{query || filter !== "all" ? "Try a different search or status." : "Visits appear after a confirmed crossing."}</span>}
              </td></tr>
            )}
          </tbody>
        </table>
      </div>
      <div className="log-footer">
        <span>{total ? `${from}–${from + rows.length - 1} of ${total} visits` : "0 visits"}</span>
        <div className="pagination">
          <button className="icon-button" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)}><ChevronLeft size={16} /></button>
          <button className="icon-button" aria-label="Next page" disabled={page >= (snapshot?.pages ?? 1)} onClick={() => setPage(page + 1)}><ChevronRight size={16} /></button>
        </div>
      </div>
    </section>
  );
}

function CameraPanel({ source, online, busy, onControl }: {
  source: Source | undefined; online: boolean; busy: boolean; onControl: (action: Action) => void;
}) {
  const viewport = useRef<HTMLDivElement>(null);
  const isCamera = source?.kind === "camera";
  const isPlaying = source?.phase === "playing";
  const hasEnded = source?.phase === "ended";
  const title = !source ? "No source" : source.kind === "demo" ? "Sample footage" : source.name;
  const phase = source?.phase;
  const canPlay = online && !busy && (phase === "paused" || phase === "playing" || phase === "ended");
  const label = isPlaying ? "Pause" : hasEnded ? "Replay" : "Play";
  const tag = isCamera ? (phase === "live" && online ? "Live" : "Camera") : source?.kind === "video" ? "MP4" : "Sample";
  const alert = !online && source ? "Local engine disconnected." : source?.message;
  const running = phase === "playing" || phase === "live";
  const feed = source?.has_frame ? running
    ? `${API}/api/feed/${source.run_id}`
    : `${API}/api/frame/${source.run_id}?v=${source.frame_sequence}`
    : null;

  return (
    <section className="panel camera-card" aria-labelledby="camera-heading">
      <div className="panel-heading camera-heading">
        <div className="heading-with-icon">
          <span className="heading-icon"><Video size={18} strokeWidth={1.8} /></span>
          <div><h2 id="camera-heading">Camera feed</h2><p title={title}>{title}</p></div>
        </div>
        <span className={`source-badge ${phase === "live" && online ? "live" : ""}`}><span />{tag}</span>
      </div>
      <div className="viewport" ref={viewport}>
        {feed ? (
          <img key={source?.run_id} src={feed} alt="Truck gate camera feed" />
        ) : (
          <div className="feed-empty"><Video size={32} strokeWidth={1.45} /><span>{source?.phase === "error" ? "Feed unavailable" : source ? "Waiting for video" : "Connecting to local engine"}</span></div>
        )}
        {source?.has_frame && (
          <div className="feed-hud"><span>CAM 01</span><span>{isCamera ? "GATE" : timecode(source.position)}</span></div>
        )}
        {alert && <div className="feed-alert" role="status"><CircleAlert size={16} />{alert}</div>}
      </div>
      <div className="camera-controls">
        {!isCamera ? (
          <>
            <button className="icon-button playback-button" disabled={!canPlay} aria-label={label} title={label}
              onClick={() => onControl(isPlaying ? "pause" : hasEnded ? "replay" : "play")}>
              {isPlaying ? <Pause size={17} fill="currentColor" /> : hasEnded ? <RotateCcw size={17} /> : <Play size={16} fill="currentColor" />}
            </button>
            <div className="timeline">
              <span>{timecode(source?.position ?? 0)}</span>
              <progress aria-label="Playback position" value={source?.position ?? 0} max={source?.duration || 1} />
              <span>{source?.duration ? timecode(source.duration) : "—"}</span>
            </div>
            {!hasEnded && (
              <button className="icon-button" aria-label="Restart clip" title="Restart clip" disabled={!source?.has_frame || !online || busy}
                onClick={() => onControl("replay")}><RotateCcw size={16} /></button>
            )}
          </>
        ) : (
          <span className="live-caption"><span className={phase === "live" && online ? "green" : ""} />
            {phase === "live" && online ? "Streaming locally" : phase === "error" ? "Feed unavailable" : "Connecting"}
          </span>
        )}
        <button className="icon-button overlay-toggle" aria-label="Gate overlay" aria-pressed={source?.overlay ?? false}
          title="Toggle gate line and truck boxes" disabled={!source?.has_frame || !online || busy} onClick={() => onControl("overlay")}><Focus size={17} /></button>
        <button className="icon-button" aria-label="Fullscreen feed" title="Fullscreen feed" disabled={!source?.has_frame}
          onClick={() => { void viewport.current?.requestFullscreen().catch(() => undefined); }}><Maximize size={16} /></button>
      </div>
    </section>
  );
}

function CapturePanel({ visit, source, selected, clear }: {
  visit: Visit | null; source: Source | undefined; selected: number | null; clear: () => void;
}) {
  const crop = visit?.has_crop && source ? `${API}/api/visits/${source.run_id}/${visit.id}/plate?v=${encodeURIComponent(visit.captured_at ?? "")}` : null;
  const quality = visit?.confidence;
  const confidence = quality == null ? null : (quality * 100 >= 99.95 ? "99.9" : (quality * 100).toFixed(1).replace(/\.0$/, ""));
  return (
    <section className="panel capture-card" aria-labelledby="capture-heading">
      <div className="panel-heading capture-heading">
        <div className="heading-with-icon">
          <span className="heading-icon"><ScanLine size={18} strokeWidth={1.8} /></span>
          <div><h2 id="capture-heading">Plate recognition</h2><p>{selected ? "Selected visit" : "Latest gate passage"}</p></div>
        </div>
        {selected ? <button type="button" className="text-button" onClick={clear}>Back to latest</button> :
          visit && <span className={`capture-badge ${visit.plate ? "" : "review"}`}>{visit.plate ? "Captured" : "Review"}</span>}
      </div>
      <div className="capture-content">
        <div className={`plate-image ${crop ? "has-crop" : ""}`}>
          {crop ? <img key={crop} src={crop} alt={visit?.plate ? `Captured plate ${visit.vehicle_id}` : "Unreadable plate crop"} /> :
            <><ScanLine size={24} strokeWidth={1.5} /><span>No plate image</span></>}
        </div>
        <div className="capture-details">
          <span className="capture-label">Recognized text</span>
          <strong className={`plate-text ${visit?.plate ? "" : "unknown"}`}>{visit?.plate ? visit.vehicle_id : visit ? "Unreadable" : "—"}</strong>
          <div className="capture-meta">
            {confidence && <span className="confidence"><span aria-hidden="true" />{confidence}% confidence</span>}
            {visit?.captured_at && <span className="capture-time" title="Plate capture time"><Clock3 size={14} />{formatTime(visit.captured_at)}</span>}
            {visit && !visit.time_in && <span className="unmatched">Unmatched exit</span>}
          </div>
        </div>
      </div>
    </section>
  );
}

export function Dashboard() {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [connection, setConnection] = useState<"loading" | "online" | "offline">("loading");
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<number | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [configuring, setConfiguring] = useState(false);
  const [busy, setBusy] = useState(false);
  const [controlError, setControlError] = useState("");
  const [now, setNow] = useState<Date | null>(null);

  useEffect(() => {
    const tick = () => setNow(new Date());
    tick();
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    const active = new AbortController();
    let timer: number;
    async function update() {
      const params = new URLSearchParams({ q: query.trim(), status: filter, page: String(page) });
      if (selected) params.set("selected", String(selected));
      try {
        const response = await fetch(`${API}/api/state?${params}`, {
          signal: AbortSignal.any([active.signal, AbortSignal.timeout(4500)]), cache: "no-store",
        });
        if (!response.ok) throw new Error("Local engine unavailable");
        const data: Snapshot = await response.json();
        if (!active.signal.aborted) {
          setSnapshot(data);
          setConnection("online");
        }
      } catch {
        if (!active.signal.aborted) setConnection("offline");
      } finally {
        if (!active.signal.aborted) timer = window.setTimeout(update, 650);
      }
    }
    void update();
    return () => { active.abort(); window.clearTimeout(timer); };
  }, [filter, page, query, refresh, selected]);

  function resetSelection() {
    setPage(1);
    setSelected(null);
    setFilter("all");
    setQuery("");
  }

  async function control(action: Action) {
    setControlError("");
    setBusy(true);
    try {
      const source = await post<Source>("control", { action });
      if (action === "replay") resetSelection();
      else setSnapshot((current) => current && current.source.run_id === source.run_id ? { ...current, source } : current);
      setRefresh((value) => value + 1);
    } catch (error) {
      setControlError(error instanceof Error ? error.message : "Could not control playback.");
    } finally {
      setBusy(false);
    }
  }

  const source = snapshot?.source;
  const chosen = (selected && snapshot?.visits.find((row) => row.id === selected)) || snapshot?.selected || snapshot?.latest || null;
  return (
    <>
      <header className="app-header">
        <div className="shell header-inner">
          <div className="brand"><span className="brand-icon"><ScanLine size={23} strokeWidth={2.1} /></span>Gatewatch</div>
          <div className="header-meta">
            <span className={`connection ${connection}`}><span />{connection === "online" ? "Local engine online" : connection === "offline" ? "Engine disconnected" : "Connecting"}</span>
            <time className="header-clock" dateTime={now?.toISOString()}>{now ? formatTime(now) : "––:––:––"}</time>
          </div>
        </div>
      </header>
      <main className="shell main">
        <div className="page-heading">
          <div>
            <h1>Truck gate monitor</h1>
            <div className="page-context"><span>Gate 01</span>{now && <><span className="context-divider" /><span><CalendarDays size={15} />{formatDate(now)}</span></>}</div>
          </div>
          <button className="button source-button" onClick={() => setConfiguring(true)} disabled={connection !== "online"}>
            <SlidersHorizontal size={17} /> Change source
          </button>
        </div>
        {controlError && <p className="action-error" role="alert"><CircleAlert size={17} />{controlError}</p>}
        <div className="dashboard-grid">
          <div className="left-column">
            <div className="metrics" aria-label="Vehicle totals">
              <Metric label="On premises" value={snapshot?.stats.on_site} icon={Truck} color="cyan" />
              <Metric label="Arrivals" value={snapshot?.stats.entries} icon={LogIn} color="green" />
              <Metric label="Departures" value={snapshot?.stats.exits} icon={LogOut} color="violet" />
            </div>
            <VisitLog {...{ snapshot, filter, setFilter, query, setQuery, setPage, selected, setSelected, now }} />
          </div>
          <div className="right-column">
            <CameraPanel source={source} online={connection === "online"} busy={busy} onControl={control} />
            <CapturePanel visit={chosen} source={source} selected={selected} clear={() => setSelected(null)} />
          </div>
        </div>
        <footer className="dashboard-footer">
          <span><Cpu size={15} /> Local CPU processing</span>
          <span>{source?.analysis_ms ? `${Math.round(source.analysis_ms)} ms analysis · ${source.track_count} tracked` : source ? `${source.analysis_fps} FPS analysis target` : ""}</span>
        </footer>
      </main>
      {configuring && <SourceDialog source={source} onClose={() => setConfiguring(false)} onApply={() => {
        setConfiguring(false);
        resetSelection();
        setControlError("");
        setRefresh((value) => value + 1);
      }} />}
    </>
  );
}
