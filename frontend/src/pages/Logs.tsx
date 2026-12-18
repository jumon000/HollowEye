import { Fragment, useEffect, useState } from "react";
import { api, LogLine, ZONES, zoneH } from "../lib/api";
import { Page } from "../components/ui";

export default function Logs() {
  const [rows, setRows] = useState<LogLine[]>([]);
  const [videos, setVideos] = useState<any[]>([]);
  const [f, setF] = useState({ video_id: "", object_type: "", zone: "" });
  const [open, setOpen] = useState<number | null>(null);
  const run = (o = f) => api.logs(o).then(setRows);
  useEffect(() => { api.videos().then(setVideos); run(); }, []);
  const set = (k: string, v: string) => { const n = { ...f, [k]: v }; setF(n); run(n); };
  return (
    <Page title="Logs" sub="Every detection, written the way an owner would read it — one line per object, with its time, zone and track.">
      <div className="card row" style={{ marginBottom: 14 }}>
        <select value={f.video_id} onChange={(e) => set("video_id", e.target.value)}><option value="">all patrols</option>{videos.map((v) => <option key={v.video_id} value={v.video_id}>{v.title || v.video_id}</option>)}</select>
        <select value={f.object_type} onChange={(e) => set("object_type", e.target.value)}><option value="">any object</option>{["person", "vehicle", "animal", "package"].map((o) => <option key={o}>{o}</option>)}</select>
        <select value={f.zone} onChange={(e) => set("zone", e.target.value)}><option value="">any zone</option>{ZONES.map((z) => <option key={z} value={z}>{zoneH(z)}</option>)}</select>
        <span className="mono" style={{ color: "var(--muted)" }}>{rows.length} log lines</span>
      </div>
      <div className="card" style={{ padding: 4 }}><table>
        <thead><tr><th>Time</th><th>Log</th><th>Track</th><th>Patrol</th></tr></thead>
        <tbody>{rows.map((r) => <Fragment key={r.event_id}>
          <tr className="click" onClick={() => setOpen(open === r.event_id ? null : r.event_id)}>
            <td className="t">{r.time}</td><td><b>{r.line}</b>{r.action && <span className="mono" style={{ color: "var(--muted)" }}> · {r.action}</span>}</td>
            <td className="mono">{r.track_id}</td><td className="mono">{r.video_id}</td></tr>
          {open === r.event_id && <tr className="detail"><td colSpan={4}><div style={{ maxWidth: 360 }}>{r.image_url && <div className="frame"><img src={r.image_url} alt="" /></div>}<div className="mono" style={{ marginTop: 6, color: "var(--muted)" }}>frame #{r.frame_id}</div></div></td></tr>}
        </Fragment>)}</tbody></table></div>
    </Page>);
}
