import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Alert, api } from "../lib/api";
import { Badge, Kpi, Page } from "../components/ui";

const SEV = ["critical", "high", "medium", "low"];
const NAVY = "#0b1f3a";

export default function Overview() {
  const [s, setS] = useState<any>(null);
  const [sum, setSum] = useState<any[]>([]);
  const [al, setAl] = useState<Alert[]>([]);
  const [ex, setEx] = useState<any[]>([]);
  useEffect(() => { api.stats().then(setS); api.summary().then(setSum); api.alerts({}).then((a) => setAl(a.filter((x) => !x.is_info).reverse())); api.explain().then(setEx); }, []);
  if (!s) return <Page title="Overview">Loading…</Page>;
  const grouped: { a: Alert; n: number }[] = [];
  al.forEach((a) => { const g = grouped.find((x) => x.a.message === a.message && x.a.video_id === a.video_id); if (g) g.n += 1; else grouped.push({ a, n: 1 }); });
  grouped.splice(6);
  const types = Object.entries(s.events_by_type).map(([k, v]) => ({ k, v: v as number })).sort((a, b) => b.v - a.v);
  return (
    <Page title="Overview" sub="Everything the drone saw, remembered and flagged — across all indexed patrols.">
      <div className="card" style={{ background: NAVY, color: "#f6f1e4", marginBottom: 16 }}>
        <h2 style={{ color: "#aab6cc", textTransform: "uppercase", fontSize: 11, letterSpacing: ".7px" }}>One-sentence summaries</h2>
        {sum.map((v) => <p key={v.video_id} style={{ margin: "6px 0" }}><b className="mono" style={{ color: "#ffd9b0" }}>{v.video_id}</b> — {v.summary}</p>)}
      </div>
      <div className="grid g4" style={{ marginBottom: 16 }}>
        <Kpi navy label="Frames indexed" value={s.frames} note={`${s.events} events · ${s.tracks} tracks`} />
        <Kpi label="Alerts" value={s.alerts} note={SEV.filter((k) => s.alerts_by_severity[k]).map((k) => `${s.alerts_by_severity[k]} ${k}`).join(" · ")} />
        <Kpi label="Rules checked / event" value={`${s.avg_rules_checked} of ${s.total_rules}`} note="indexed lookup, not brute force" />
        <Kpi label="VLM calls saved" value={`${s.vlm_calls_saved_pct}%`} note={`pHash dedup · ${s.ingest.kept}/${s.ingest.sampled} frames described`} />
      </div>
      <div className="grid g21" style={{ marginBottom: 16 }}>
        <div className="card"><h2>Events by hour of day (local)</h2>
          <ResponsiveContainer width="100%" height={230}><BarChart data={s.events_by_hour}><CartesianGrid stroke="#e7e9ee" vertical={false} /><XAxis dataKey="hour" tick={{ fontSize: 11 }} /><YAxis allowDecimals={false} tick={{ fontSize: 11 }} width={28} />
            <Tooltip cursor={{ fill: "#e7e9ee" }} /><Bar dataKey="events" fill={NAVY} radius={[4, 4, 0, 0]} /></BarChart></ResponsiveContainer></div>
        <div className="card"><h2>Object breakdown</h2>
          <ResponsiveContainer width="100%" height={230}><BarChart data={types} layout="vertical"><CartesianGrid stroke="#e7e9ee" horizontal={false} /><XAxis type="number" allowDecimals={false} tick={{ fontSize: 11 }} /><YAxis type="category" dataKey="k" width={64} tick={{ fontSize: 12 }} />
            <Tooltip cursor={{ fill: "#e7e9ee" }} /><Bar dataKey="v" radius={[0, 4, 4, 0]}>{types.map((_, i) => <Cell key={i} fill={i === 0 ? NAVY : "#8b94a7"} />)}</Bar></BarChart></ResponsiveContainer></div>
      </div>
      <div className="grid g12">
        <div className="card"><h2>Latest alerts</h2>
          <table><tbody>{grouped.map(({ a, n }) => <tr key={a.alert_id}><td><Badge sev={a.severity} /></td><td><b>{a.message}</b>{n > 1 && <span className="mono" style={{ color: "var(--muted)" }}> �{n} people</span>}<div style={{ color: "var(--muted)", fontSize: 12.5 }}>{a.recommendation}</div></td><td className="mono">{a.video_id}</td></tr>)}</tbody></table></div>
        <div className="card"><h2>Index → query proof (EXPLAIN)</h2>
          {ex.map((q) => <div key={q.query} style={{ marginBottom: 9 }}><div style={{ fontWeight: 600 }}>{q.query}</div><div className="mono" style={{ color: "var(--muted)" }}>{q.plan[0]}</div></div>)}</div>
      </div>
    </Page>);
}
