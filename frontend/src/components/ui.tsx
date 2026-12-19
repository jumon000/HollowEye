import { ReactNode, useState } from "react";
import { Box, RESTRICTED, ZONES, zoneH } from "../lib/api";

const BOX_COL: Record<string, string> = { person: "#e74c3c", vehicle: "#3498db", animal: "#2ecc71", package: "#f1c40f" };
/** Detector boxes over an image shown with object-fit: cover. The SVG uses the image's natural size as its viewBox with
 *  preserveAspectRatio="slice", so it is cropped exactly like the image and the boxes stay aligned. */
export function BoxedImg({ src, alt, boxes, labels = true }: { src: string; alt?: string; boxes?: Box[]; labels?: boolean }) {
  const [nat, setNat] = useState<[number, number] | null>(null);
  const show = boxes && boxes.length > 0 && nat;
  return (<>
    <img src={src} alt={alt ?? ""} onLoad={(e) => setNat([e.currentTarget.naturalWidth, e.currentTarget.naturalHeight])} />
    {show && <svg className="boxes" viewBox={`0 0 ${nat![0]} ${nat![1]}`} preserveAspectRatio="xMidYMid slice">
      {boxes!.map((b, i) => {
        const [W, H] = nat!; const [x1, y1, x2, y2] = b.bbox; const c = BOX_COL[b.type ?? ""] ?? "#f5f1e8"; const sw = Math.max(2, W / 400);
        return <g key={i}><rect x={x1 * W} y={y1 * H} width={(x2 - x1) * W} height={(y2 - y1) * H} fill={b.hi ? "rgba(255,214,10,.12)" : "none"} stroke={b.hi ? "#ffd60a" : c} strokeWidth={b.hi ? sw * 1.6 : sw} rx={sw} />
          {labels && b.label && <text x={x1 * W + sw} y={Math.max(y1 * H - sw * 2, W / 70)} fontSize={W / 70} fill="#fff" stroke="#08150f" strokeWidth={W / 700} paintOrder="stroke" fontFamily="ui-monospace, monospace">{b.label}{b.track ? ` · ${b.track}` : ""}</text>}</g>;
      })}</svg>}
  </>);
}

export const Badge = ({ sev, info }: { sev: string; info?: boolean | number }) => <span className={`badge ${info ? "info" : sev}`}>{info ? "info" : sev}</span>;
export const Kpi = ({ label, value, note, navy }: { label: string; value: ReactNode; note?: string; navy?: boolean }) => (
  <div className={`card kpi ${navy ? "navy" : ""}`}><span className="l">{label}</span><span className="v">{value}</span>{note && <span className="n">{note}</span>}</div>);
export const Page = ({ title, sub, children }: { title: string; sub?: string; children: ReactNode }) => (<><h1>{title}</h1><p className="sub">{sub}</p>{children}</>);

export function ZoneMap({ zone }: { zone?: string | null }) {
  return <div className="zonemap">{ZONES.map((z) => <div key={z} className={`${z === zone ? "on" : ""} ${RESTRICTED.includes(z) ? "restricted" : ""}`}>{zoneH(z)}</div>)}</div>;
}

export function FrameView({ frame, caption }: { frame: { image_url?: string | null; zone?: string | null; time?: string; alt_m?: number | null; description?: string | null; boxes?: Box[] } | null; caption?: boolean }) {
  if (!frame) return <div className="frame"><div className="ov top"><span className="pill">waiting for first frame…</span></div></div>;
  return (<>
    <div className="frame">
      {frame.image_url ? <BoxedImg src={frame.image_url} alt={frame.description ?? "frame"} boxes={frame.boxes} /> : <ZoneMap zone={frame.zone} />}
      <div className="ov top"><span className="pill">{zoneH(frame.zone)}</span><span className="pill">{frame.time}</span></div>
      <div className="ov bot"><span className="pill">alt {frame.alt_m ?? "—"} m</span><span className="pill">{frame.boxes?.length ? `${frame.boxes.length} detection${frame.boxes.length > 1 ? "s" : ""}` : frame.image_url ? "video frame" : "text-sim frame"}</span></div>
    </div>
    {caption !== false && <div className="caption">{frame.description}</div>}
  </>);
}

export function Thumb({ image_url, time, zone, text, id, boxes }: { image_url?: string | null; time?: string; zone?: string | null; text?: string | null; id?: number; boxes?: Box[] }) {
  return (<div className="thumb"><div className="im">{image_url ? <BoxedImg src={image_url} boxes={boxes} labels={false} /> : zoneH(zone)}</div>
    <div className="tx"><span className="t">{time} · {zoneH(zone)}{id ? ` · #${id}` : ""}</span>{text}</div></div>);
}

const secs = (ms?: number | null) => (ms == null ? "—" : `${(ms / 1000).toFixed(1)} s`);
function Bar({ label, value, max, note }: { label: string; value: number; max: number; note?: string }) {
  return (<div style={{ minWidth: 150, flex: 1 }}><div className="row" style={{ justifyContent: "space-between", fontSize: 12 }}><span>{label}</span><b className="mono">{value}{note}</b></div>
    <div className="progress"><i style={{ width: `${max ? Math.min(100, (100 * value) / max) : 0}%` }} /></div></div>);
}
/** Live pipeline status for an ingest job: sampled → kept → described, workers busy, VLM latency and time-to-first-alert. */
export function IngestStrip({ ing }: { ing: any }) {
  if (ing.stage === "error") return <div className="card err" style={{ marginBottom: 16 }}>Ingest failed: {ing.error}</div>;
  const sampled = ing.sampled ?? 0, kept = ing.kept ?? 0, described = ing.described ?? 0;
  return (
    <div className="card" style={{ marginBottom: 16 }}>
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 10 }}>
        <h2 style={{ margin: 0 }}>Ingest · {ing.label} <span className="mono" style={{ color: "var(--muted)", fontWeight: 400 }}>{ing.stage === "done" ? "done" : ing.stage}</span></h2>
        <span className="row">{ing.ttfa_ms != null && <span className="count" style={{ fontSize: 12 }}>First alert in {secs(ing.ttfa_ms)}</span>}
          {ing.stage === "done" && <span className="count" style={{ fontSize: 12, background: "var(--ok)" }}>Total {secs(ing.total_ms ?? ing.elapsed_ms)}</span>}</span></div>
      <div className="row" style={{ gap: 18, alignItems: "flex-start" }}>
        <Bar label="sampled" value={sampled} max={Math.max(sampled, 1)} /><Bar label="kept after dedup" value={kept} max={Math.max(sampled, 1)} />
        <Bar label="described" value={described} max={Math.max(kept, 1)} />
        <div style={{ minWidth: 190, fontSize: 12.5 }} className="mono">queued {ing.queued ?? 0} · in flight {ing.in_flight ?? 0}<br />VLM p50 {ing.p50_vlm_ms ?? "—"} ms · p95 {ing.p95_vlm_ms ?? "—"} ms<br />dead-lettered {ing.dead_lettered ?? 0} · cached {ing.cache_hits ?? 0}</div>
      </div>
    </div>);
}
/** Completed ingest runs side by side — the streaming-vs-sequential comparison. */
export function RunsTable({ runs }: { runs: any[] }) {
  return (<div className="card" style={{ marginBottom: 16 }}><h2>Ingest runs</h2>
    <table><thead><tr><th>Run</th><th>Mode</th><th>Time to first alert</th><th>Total time</th><th>VLM calls</th><th>Alerts</th></tr></thead>
      <tbody>{runs.map((r, i) => <tr key={i}><td>{r.label}</td><td className="mono">{r.mode}{r.workers ? ` ×${r.workers}` : ""}</td><td className="t">{secs(r.ttfa_ms)}</td><td className="t">{secs(r.total_ms)}</td><td className="mono">{r.vlm_calls}</td><td className="mono">{r.alerts}</td></tr>)}</tbody></table></div>);
}
