import { useEffect, useState } from "react";

const secs = (s: number) => (s >= 60 ? `${Math.floor(s / 60)} min` : `${s} s`);
const words = (s: string) => s.replace(/_/g, " ");

/** Per-object behaviour, dwell, authorisation and evidence for one patrol. Ids are temporary tracks, not identities. */
export default function Tracks({ videoId, refresh }: { videoId: string; refresh: number }) {
  const [rows, setRows] = useState<any[]>([]);
  useEffect(() => { fetch(`/api/tracks?video_id=${encodeURIComponent(videoId)}`).then((r) => (r.ok ? r.json() : [])).then(setRows).catch(() => setRows([])); }, [videoId, refresh]);
  if (!rows.length) return null;
  return (
    <div className="card" style={{ marginBottom: 16, overflowX: "auto" }}><h2>Tracked objects <span className="mono" style={{ color: "var(--muted)", fontWeight: 400 }}>temporary track ids · behaviour is an observation, not proof of intent</span></h2>
      <table><thead><tr><th>Track</th><th>Zone</th><th>Behaviour</th><th>Dwell</th><th>Authorisation</th><th>Confidence</th><th>Assessment</th></tr></thead>
        <tbody>{rows.slice(0, 20).map((t) => <tr key={t.track_key}><td className="mono">{t.track_id}</td><td>{words(t.zone)}</td><td>{words(t.behavior)}</td><td className="t">{secs(t.dwell_seconds)}</td>
          <td><span className={`badge ${t.authorization === "verified" ? "status" : "off"}`}>{words(t.authorization)}</span>{t.evidence?.length ? <div className="mono" style={{ color: "var(--muted)" }}>{t.evidence.map(words).join(", ")}</div> : null}</td>
          <td className="mono">{t.confidence != null ? `${Math.round(t.confidence * 100)}%` : "—"}{t.coverage != null ? ` · seen ${Math.round(t.coverage * 100)}%` : ""}</td>
          <td>{t.note}</td></tr>)}</tbody></table></div>);
}
