import { Fragment, useEffect, useState } from "react";
import { Badge } from "../components/ui";
import { api, Alert, LogLine, ZONES, zoneH } from "../lib/api";

const RANK: Record<string, number> = { low: 1, medium: 2, high: 3, critical: 4 };

/** Highest alert severity per sighting; an alert without a track marks every line of its frame. */
function severities(alerts: Alert[]) {
  const out = new Map<string, string>();
  alerts.filter((a) => !a.is_info).forEach((a) => {
    const key = `${a.video_id}|${a.frame_id}|${a.track_id ?? ""}`;
    if ((RANK[a.severity] ?? 0) > (RANK[out.get(key) ?? ""] ?? 0)) out.set(key, a.severity);
  });
  return out;
}

export default function Logs() {
  const [sev, setSev] = useState(new Map<string, string>());
  const [rows, setRows] = useState<LogLine[]>([]);
  const [videos, setVideos] = useState<any[]>([]);
  const [f, setF] = useState({ video_id: "", object_type: "", zone: "" });
  const [open, setOpen] = useState<number | null>(null);
  const run = (o = f) => api.logs(o).then(setRows);
  useEffect(() => { api.videos().then(setVideos); api.alerts().then((a) => setSev(severities(a))); run(); }, []);
  const set = (k: string, v: string) => { const n = { ...f, [k]: v }; setF(n); run(n); };
  return (
    <div className="wide">
      <div className="filters">
        <select value={f.video_id} onChange={(e) => set("video_id", e.target.value)}><option value="">all patrols</option>{videos.map((v) => <option key={v.video_id} value={v.video_id}>{v.title || v.video_id}</option>)}</select>
        <select value={f.object_type} onChange={(e) => set("object_type", e.target.value)}><option value="">any object</option>{["person", "vehicle", "animal", "package"].map((o) => <option key={o}>{o}</option>)}</select>
        <select value={f.zone} onChange={(e) => set("zone", e.target.value)}><option value="">any zone</option>{ZONES.map((z) => <option key={z} value={z}>{zoneH(z)}</option>)}</select>
        <span className="mono" style={{ color: "var(--muted)" }}>{rows.length} log lines</span>
      </div>
      <div className="card" style={{ padding: 4 }}><table>
        <thead><tr><th>Alert</th><th>Time</th><th>Log</th><th>Track</th><th>Patrol</th></tr></thead>
        <tbody>{rows.map((r) => <Fragment key={r.event_id}>
          <tr className="click" onClick={() => setOpen(open === r.event_id ? null : r.event_id)}>
            <td className="tag">{(() => { const s = sev.get(`${r.video_id}|${r.frame_id}|${r.track_id}`) ?? sev.get(`${r.video_id}|${r.frame_id}|`); return s ? <Badge sev={s} /> : null; })()}</td>
            <td className="t" style={{ whiteSpace: "nowrap" }}>{r.date ? `${r.date} ` : ""}{r.time}</td><td><b>{r.line}</b>{r.action && <span className="mono" style={{ color: "var(--muted)" }}> · {r.action}</span>}</td>
            <td className="mono">{r.track_id}</td><td className="mono">{r.video_id}</td></tr>
          {open === r.event_id && <tr className="detail"><td colSpan={5}><div style={{ maxWidth: 360 }}>{r.image_url && <div className="frame"><img src={r.image_url} alt="" /></div>}<div className="mono" style={{ marginTop: 6, color: "var(--muted)" }}>frame #{r.frame_id}</div></div></td></tr>}
        </Fragment>)}</tbody></table></div>
    </div>);
}
