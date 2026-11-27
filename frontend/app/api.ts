export const API = process.env.NEXT_PUBLIC_GATEWATCH_API ?? "http://127.0.0.1:8000";

export type SourceKind = "demo" | "video" | "camera";
export type Phase = "loading" | "paused" | "playing" | "ended" | "live" | "reconnecting" | "error";
export type Status = "in" | "out";
export type Filter = "all" | Status;
export type Action = "play" | "pause" | "replay" | "overlay";

export interface Gate {
  axis: "x" | "y";
  position: number;
  inbound: "increasing" | "decreasing";
}

export const DEFAULT_GATE: Gate = { axis: "x", position: 0.52, inbound: "increasing" };

export interface Source {
  run_id: string;
  kind: SourceKind;
  phase: Phase;
  name: string;
  gate: Gate;
  position: number;
  duration: number | null;
  analysis_fps: number;
  analysis_ms: number | null;
  message: string | null;
  track_count: number;
  width: number;
  height: number;
  has_frame: boolean;
  frame_sequence: number;
  overlay: boolean;
}

export interface Visit {
  id: number;
  vehicle_id: string;
  plate: string | null;
  time_in: string | null;
  time_out: string | null;
  updated_at: string;
  captured_at: string | null;
  confidence: number | null;
  has_crop: boolean;
  status: Status;
}

export interface Snapshot {
  source: Source;
  stats: { on_site: number; entries: number; exits: number };
  visits: Visit[];
  latest: Visit | null;
  selected: Visit | null;
  total: number;
  page: number;
  pages: number;
  page_size: number;
}

export async function post<T>(endpoint: string, body: FormData | object): Promise<T> {
  const isForm = body instanceof FormData;
  const response = await fetch(`${API}/api/${endpoint}`, {
    method: "POST",
    headers: isForm ? { "X-Gatewatch": "1" } : { "X-Gatewatch": "1", "Content-Type": "application/json" },
    body: isForm ? body : JSON.stringify(body),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => null);
    const message = typeof data?.detail === "string" ? data.detail : "Check the source settings and try again.";
    throw new Error(message);
  }
  return response.json() as Promise<T>;
}

const clock = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const fullDate = new Intl.DateTimeFormat("en-GB", { weekday: "long", day: "numeric", month: "long" });
const shortDate = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" });

export function formatTime(value: string | Date) {
  return clock.format(new Date(value));
}

export function formatDate(value: string | Date) {
  return fullDate.format(new Date(value));
}

export function formatShortDate(value: string | Date) {
  return shortDate.format(new Date(value));
}

export function timecode(seconds: number) {
  const full = Math.max(0, Math.floor(seconds));
  const hours = Math.floor(full / 3600);
  const minutes = Math.floor((full % 3600) / 60);
  const remainder = String(full % 60).padStart(2, "0");
  return [hours ? String(hours).padStart(2, "0") : null, String(minutes).padStart(2, "0"), remainder]
    .filter(Boolean).join(":");
}
