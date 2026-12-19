import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Alert, api, groupAlerts, LogLine } from "../lib/api";
import { Badge, BoxedImg, Kpi, Page, Thumb } from "../components/ui";

const SEV = ["critical", "high", "medium", "low"];
const NAVY = "var(--accent)";
const BRIEF: [string, string, string][] = [
  ["Telemetry + video frames", "Time · zone · altitude per frame; real drone footage, text-sim and clip upload", "/replay"],
  ["Real object detection", "YOLO11 + tiled inference for small aerial objects, boxes on every frame", "/search"],
  ["Objects and events, logged", "“Blue Ford F150 spotted at basement, 12:00.”", "/logs"],
  ["Alerts from rules", "17 residential rules + anomaly layer, each with a recommended action", "/alerts"],
  ["Frame-by-frame index", "Query by time, object, colour or meaning", "/search"],
  ["Context across the video", "Tracks remember visits, dwell time and history", "/alerts"],
  ["One-sentence summary", "Per patrol, at the top of this page", "/briefing"],
  ["Follow-up questions", "“What objects were in the video?”", "/chat"],
  ["Rules you can write", "English → validate → backtest → activate", "/rules"],
];

export default function Overview() {
  const [s, setS] = useState<any>(null);
  const [sum, setSum] = useState<any[]>([]);
  const [vid, setVid] = useState("night_loiter");
  const [al, setAl] = useState<Alert[]>([]);
  const [logs, setLogs] = useState<LogLine[]>([]);
  const [ex, setEx] = useState<any[]>([]);
  const [ai, setAi] = useState<any>(null);
  useEffect(() => { api.stats().then(setS); api.ai().then(setAi).catch(() => null);
    api.summary().then((r) => { setSum(r); const real = r.find((v) => v.source_url && !v.source_url.startsWith("text-sim") && !v.video_id.startsWith("synthetic")); if (real) setVid(real.video_id); }); api.explain().then(setEx); }, []);
  useEffect(() => { api.alerts({ video_id: vid }).then((a) => setAl(a.filter((x) => !x.is_info).reverse())); api.logs({ video_id: vid, limit: 200 }).then(setLogs); }, [vid]);
  if (!s) return <Page title="Briefing">Loading…</Page>;
  const cur = sum.find((x) => x.video_id === vid);
  const groups = groupAlerts(al);
  const heroRow = (al[0]?.image_url ? logs.find((l) => l.frame_id === al[0].frame_id) : null) ?? logs.reduce<LogLine | null>((best, l) => (l.image_url && (!best || logs.filter((x) => x.frame_id === l.frame_id).length > logs.filter((x) => x.frame_id === best.frame_id).length) ? l : best), null);
  const hero = al[0]?.image_url ?? heroRow?.image_url;
  const heroBoxes = heroRow ? logs.filter((l) => l.frame_id === heroRow.frame_id).flatMap((l) => (l.boxes ?? []).map((b) => ({ ...b, hi: false, label: l.line.replace(/ spotted at.*/, "") }))) : [];
  const frames = logs.filter((l) => l.image_url).filter((l, i, a) => a.findIndex((x) => x.frame_id === l.frame_id) === i).slice(0, 4);
  const types = Object.entries(s.events_by_type).map(([k, v]) => ({ k, v: v as number })).sort((a, b) => b.v - a.v);
  return (
    <Page title="Briefing" sub="A drone patrols one gated apartment complex every day: gate, lobby, basement, garden, terrace and boundary walls. This is what it saw, what it remembered and what it flagged.">
      <div className="hero">
        <div>
          <div className="eyebrow">One-sentence summary · <span className="src">{cur?.summary_source === "template" || !cur ? "template (no LLM key set)" : `written by ${cur.summary_source}`}</span></div>
          <div className="sum">{cur?.summary ?? "…"}</div>
          <div className="tabs">{sum.map((v) => <span key={v.video_id} className={v.video_id === vid ? "on" : ""} onClick={() => setVid(v.video_id)}>{v.title}</span>)}</div>
        </div>
        <div className="frame">{hero ? <BoxedImg src={hero} boxes={heroBoxes} /> : null}</div>
      </div>
      {ai && <div className="aistrip"><span><i>detector</i>{ai.detector}</span><span><i>vision LLM</i>{ai.vlm ?? "off"}</span><span><i>summary LLM</i>{ai.llm}</span><span><i>chat agent</i>{ai.agent === "llm" ? "LLM + typed tools" : "deterministic router"}</span></div>}

      <div className="grid g3" style={{ marginBottom: 16, alignItems: "start" }}>
        <div className="card panel"><h2>Logs <Link to="/logs">all logs →</Link></h2>
          {logs.slice(0, 7).map((l) => <div key={l.event_id} className="logline"><span className="t">{l.time}</span><span>{l.line}</span></div>)}</div>
        <div className="card panel"><h2>Alerts <Link to="/alerts">all alerts →</Link></h2>
          {groups.length === 0 && <div style={{ color: "var(--muted)" }}>Nothing needed attention in this patrol.</div>}
          {groups.slice(0, 5).map(({ head: a, items }) => <div key={a.alert_id} className="alrow"><Badge sev={a.severity} />
            <div><b>{a.message}</b>{items.length > 1 && <span className="count">×{items.length}</span>}<div style={{ color: "var(--muted)", fontSize: 12.5 }}>{a.recommendation}</div></div></div>)}</div>
        <div className="card panel"><h2>Indexed frames <Link to="/search">search all →</Link></h2>
          <div className="minis">{frames.map((l) => <Thumb key={l.frame_id} image_url={l.image_url} time={l.time} zone={l.zone} id={l.frame_id} text={l.line.replace(/ spotted at.*/, "")} boxes={l.boxes} />)}</div></div>
      </div>

      <div className="grid g4" style={{ marginBottom: 16 }}>
        <Kpi navy label="Frames indexed" value={s.frames} note={`${s.events} events · ${s.tracks} tracks`} />
        <Kpi label="Alerts raised" value={s.alerts} note={SEV.filter((k) => s.alerts_by_severity[k]).map((k) => `${s.alerts_by_severity[k]} ${k}`).join(" · ")} />
        <Kpi label="Rules checked / event" value={`${s.avg_rules_checked} of ${s.total_rules}`} note="indexed lookup, not brute force" />
        <Kpi label="Vision calls saved" value={`${s.vlm_calls_saved_pct}%`} note={`pHash dedup · ${s.ingest.kept}/${s.ingest.sampled} frames described`} />
      </div>

      <h2>How this meets the brief</h2>
      <div className="brief">{BRIEF.map(([t, d, to]) => <Link key={t} to={to}><b><i>✓</i>{t}</b><span>{d}</span></Link>)}</div>

      <details className="hood"><summary>Under the hood — scale evidence</summary>
        <div className="grid g21" style={{ margin: "8px 0 16px" }}>
          <div className="card"><h2>Events by hour of day (local)</h2>
            <ResponsiveContainer width="100%" height={210}><BarChart data={s.events_by_hour}><CartesianGrid stroke="var(--line)" vertical={false} /><XAxis dataKey="hour" tick={{ fontSize: 11 }} /><YAxis allowDecimals={false} tick={{ fontSize: 11 }} width={28} />
              <Tooltip cursor={{ fill: "var(--surface-2)" }} /><Bar dataKey="events" fill={NAVY} radius={[4, 4, 0, 0]} /></BarChart></ResponsiveContainer></div>
          <div className="card"><h2>Objects seen</h2>
            <ResponsiveContainer width="100%" height={210}><BarChart data={types} layout="vertical"><CartesianGrid stroke="var(--line)" horizontal={false} /><XAxis type="number" allowDecimals={false} tick={{ fontSize: 11 }} /><YAxis type="category" dataKey="k" width={64} tick={{ fontSize: 12 }} />
              <Tooltip cursor={{ fill: "var(--surface-2)" }} /><Bar dataKey="v" radius={[0, 4, 4, 0]}>{types.map((_, i) => <Cell key={i} fill={i === 0 ? NAVY : "var(--muted)"} />)}</Bar></BarChart></ResponsiveContainer></div>
        </div>
        <div className="card" style={{ marginBottom: 16 }}><h2>Streaming ingest</h2>
          <div style={{ color: "var(--muted)" }}>{s.streaming?.completed ? `${s.streaming.completed} job(s) run · average time to first alert ${s.streaming.avg_ttfa_ms != null ? (s.streaming.avg_ttfa_ms / 1000).toFixed(1) + " s" : "—"} · ${s.streaming.dead_letters_total} dead-lettered frame(s)` : "No clip has been ingested in this session yet — run the sample clip on the Replay tab to compare streaming with sequential."}</div></div>
        <div className="card"><h2>Every documented query uses an index (EXPLAIN)</h2>
          {ex.map((q) => <div key={q.query} style={{ marginBottom: 9 }}><div style={{ fontWeight: 600 }}>{q.query}</div><div className="mono" style={{ color: "var(--muted)" }}>{q.plan[0]}</div></div>)}</div>
      </details>
    </Page>);
}
