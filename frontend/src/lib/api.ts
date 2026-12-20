export type Box = { bbox: [number, number, number, number]; label?: string; type?: string | null; conf?: number; track?: string | null; action?: string | null; hi?: boolean };
export type Alert = { alert_id: number; ts: string; time: string; video_id: string; rule_id: string | null; rule_version: number | null; kind: string; severity: string;
  track_id: string | null; frame_id: number | null; zone: string | null; message: string; recommendation: string | null; reasoning: string | null;
  reasoning_source: string | null; is_info: number; image_url: string | null; frame_description: string | null };
export type Ev = { event_id: number; frame_id: number; video_id: string; ts: string; time: string; track_id: string; object_type: string; subtype: string | null; zone: string;
  action: string | null; attrs: Record<string, any>; image_url: string | null; description: string; boxes?: Box[] };
export type LogLine = { event_id: number; frame_id: number; video_id: string; time: string; date?: string; ts: string; zone: string; track_id: string; object_type: string; action: string | null; image_url: string | null; line: string; boxes?: Box[] };
export type FrameRef = { frame_id: number; ts: string; time: string; zone: string | null; image_url: string | null; description: string | null; boxes?: Box[] };
export type ChatReply = { answer: string; frames: FrameRef[]; tools: string[]; engine?: string; steps?: number };

async function j<T>(url: string, init?: RequestInit): Promise<T> {
  const r = await fetch(url, init);
  if (!r.ok) { let m = r.statusText; try { const d = await r.json(); m = JSON.stringify(d.detail ?? d); } catch { /* ignore */ } throw new Error(m); }
  return r.json();
}
const post = (u: string, body: unknown) => j<any>(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
const qs = (o: Record<string, string | number | boolean | undefined | null>) => {
  const p = new URLSearchParams(); Object.entries(o).forEach(([k, v]) => v !== undefined && v !== null && v !== "" && p.set(k, String(v))); const s = p.toString(); return s ? "?" + s : "";
};
export const api = {
  health: () => j<{ ready: boolean }>("/api/health"),
  stats: () => j<any>("/api/stats"),
  summary: () => j<{ video_id: string; title: string; summary: string; summary_source: string; source_url?: string }[]>("/api/summary"),
  ai: () => j<{ detector: string; llm: string; vlm: string | null; agent: string }>("/api/ai"),
  videos: () => j<any[]>("/api/videos"),
  alerts: (o: { severity?: string; video_id?: string } = {}) => j<Alert[]>("/api/alerts" + qs(o)),
  events: (o: Record<string, string | number | undefined> = {}) => j<Ev[]>("/api/events" + qs({ limit: 300, ...o })),
  logs: (o: Record<string, string | number | undefined> = {}) => j<LogLine[]>("/api/logs" + qs({ limit: 500, ...o })),
  search: (q: string) => j<any[]>("/api/search" + qs({ q, k: 12 })),
  explain: () => j<{ query: string; sql: string; plan: string[] }[]>("/api/explain"),
  rules: () => j<any[]>("/api/rules"),
  compile: (text: string) => post("/api/rules/compile", { text }),
  backtest: (spec: unknown) => post("/api/rules/backtest", { spec }),
  activate: (spec: unknown, source_text: string) => post("/api/rules/activate", { spec, source_text }),
  disable: (id: string) => post(`/api/rules/${id}/disable`, {}),
  uploadRules: (f: File) => { const fd = new FormData(); fd.append("file", f); return j<any>("/api/rules/upload", { method: "POST", body: fd }); },
  uploadText: (f: File) => { const fd = new FormData(); fd.append("file", f); return j<any>("/api/ingest/text", { method: "POST", body: fd }); },
  chat: (message: string, history: { me: boolean; text: string }[] = []) => post("/api/chat", { message, history }) as Promise<ChatReply>,
};
export const ZONES = ["main_gate", "driveway", "parking", "lobby", "basement", "garden", "terrace", "utility", "boundary_north", "boundary_south"];
export const RESTRICTED = ["utility", "terrace", "boundary_north", "boundary_south"];
export const zoneH = (z?: string | null) => (z ? z.replace(/_/g, " ") : "");

export type AlertGroup = { head: Alert; items: Alert[] };
/** Collapse alerts that share video + time + message (e.g. 5 people at the gate in one frame) into one row. */
export function groupAlerts(list: Alert[]): AlertGroup[] {
  const out: AlertGroup[] = [];
  list.forEach((a) => { const g = out.find((x) => x.head.video_id === a.video_id && x.head.time === a.time && x.head.message === a.message); if (g) g.items.push(a); else out.push({ head: a, items: [a] }); });
  return out;
}
