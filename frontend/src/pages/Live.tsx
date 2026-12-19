import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { api } from "../lib/api";
import Tracks from "../components/Tracks";
import { Badge, FrameView, IngestStrip, Page, RunsTable } from "../components/ui";

type Msg = any;
export default function Live() {
  const [videos, setVideos] = useState<any[]>([]);
  const [vid, setVid] = useState("night_loiter");
  const [speed, setSpeed] = useState(2);
  const [running, setRunning] = useState(false);
  const [frame, setFrame] = useState<any>(null);
  const [logs, setLogs] = useState<{ t: string; text: string; sev?: string }[]>([]);
  const [alerts, setAlerts] = useState<any[]>([]);
  const [prog, setProg] = useState({ i: 0, total: 0 });
  const [marks, setMarks] = useState<{ at: number; sev: string }[]>([]);
  const [metrics, setMetrics] = useState<any>(null);
  const [ing, setIng] = useState<any>(null);      // live ingest job: progress + status
  const [runs, setRuns] = useState<any[]>([]);       // finished ingest runs, for the streaming-vs-sequential comparison
  const [mode, setMode] = useState<"stream" | "sequential">("stream");
  const es = useRef<EventSource | null>(null);
  const logRef = useRef<HTMLDivElement>(null);
  useEffect(() => { api.videos().then(setVideos); return () => es.current?.close(); }, []);
  useEffect(() => { logRef.current?.scrollTo(0, logRef.current.scrollHeight); }, [logs]);

  const onFrame = (d: Msg, total?: number) => {
    const tot = total ?? Math.max(d.metrics?.kept ?? 0, d.i + 1);
    setFrame(d.frame); setProg({ i: d.i + 1, total: tot }); if (d.metrics) setMetrics(d.metrics);
    setLogs((l) => [...l, ...d.logs.map((t: string) => ({ t: d.time, text: t })), ...d.alerts.map((a: any) => ({ t: a.time, text: `ALERT ${a.message}`, sev: a.severity }))]);
    if (d.alerts.length) { setAlerts((x) => [...d.alerts.filter((a: any) => !a.is_info), ...x].slice(0, 8)); setMarks((x) => [...x, ...d.alerts.map((a: any) => ({ at: (d.i + 1) / tot, sev: a.severity }))]); }
  };
  const start = (v = vid, sp = speed) => {
    es.current?.close(); setLogs([]); setAlerts([]); setMarks([]); setFrame(null); setProg({ i: 0, total: 0 }); setRunning(true);
    const e = new EventSource(`/api/replay/stream?video_id=${v}&speed=${sp}`); es.current = e;
    e.onmessage = (m) => {
      const d: Msg = JSON.parse(m.data);
      if (d.type === "frame") {
        onFrame(d, d.total);
      } else if (d.type === "end") { setMetrics(d.metrics); setRunning(false); e.close(); }
    };
    e.onerror = () => { setRunning(false); e.close(); };
  };
  const stop = () => { es.current?.close(); setRunning(false); };

  const follow = (job_id: string, video_id: string, label: string) => {
    es.current?.close(); setLogs([]); setAlerts([]); setMarks([]); setFrame(null); setProg({ i: 0, total: 0 }); setRunning(false);
    setIng({ stage: "running", label, mode: label.includes("sequential") ? "sequential" : "stream" });
    const e = new EventSource(`/api/ingest/${job_id}/stream`); es.current = e;
    e.onmessage = (m) => {
      const d = JSON.parse(m.data);
      if (d.type === "frame") onFrame(d);
      else if (d.type === "progress") setIng((x: any) => ({ ...x, ...d }));
      else if (d.type === "first_alert") setIng((x: any) => ({ ...x, ttfa_ms: d.ttfa_ms }));
      else if (d.type === "done") { setIng((x: any) => ({ ...x, ...d, stage: "done" })); setRuns((r) => [{ label, ...d }, ...r].slice(0, 6)); e.close(); api.videos().then(setVideos); setVid(video_id); }
      else if (d.type === "failed") { setIng((x: any) => ({ ...x, stage: "error", error: d.error })); e.close(); }
    };
    e.onerror = () => { e.close(); };
  };
  const startJob = async (url: string, init?: RequestInit, label = "") => {
    setIng({ stage: "starting", label });
    const r = await fetch(url, init);
    if (!r.ok) { let t = await r.text(); try { t = JSON.parse(t).detail ?? t; } catch { /* keep text */ } setIng({ stage: "error", error: String(t) }); return; }
    const j = await r.json(); follow(j.job_id, j.video_id, label || `${j.mode} clip`);
  };
  const upload = (f: File) => { const fd = new FormData(); fd.append("file", f); fd.append("mode", mode); startJob("/api/ingest/clip", { method: "POST", body: fd }, `${mode} · ${f.name}`); };
  const sample = (m: "stream" | "sequential") => startJob(`/api/ingest/sample?mode=${m}&latency_ms=800&workers=6`, { method: "POST" }, `${m} · sample clip, 800 ms VLM`);
  const handoff = useLocation().state as { job_id?: string; video_id?: string; label?: string } | null;   // from the Dashboard upload card
  useEffect(() => {
    if (handoff?.job_id) follow(handoff.job_id, handoff.video_id!, handoff.label ?? "uploaded clip");
    else if (handoff?.video_id) { setVid(handoff.video_id); start(handoff.video_id); }
    return () => es.current?.close();
  }, []);
  const sevColor: Record<string, string> = { critical: "var(--critical)", high: "var(--high)", medium: "var(--medium)", low: "var(--low)" };

  return (
    <Page title="Replay" sub="Cached frames stream through a fresh tracker and rule engine — same code path as live and as backtests.">
      <div className="card row" style={{ marginBottom: 16 }}>
        <select value={vid} onChange={(e) => setVid(e.target.value)}>{videos.map((v) => <option key={v.video_id} value={v.video_id}>{v.title || v.video_id} ({v.frames} frames)</option>)}</select>
        <select value={speed} onChange={(e) => setSpeed(+e.target.value)}>{[1, 2, 4, 8].map((s) => <option key={s} value={s}>{s}× speed</option>)}</select>
        {running ? <button onClick={stop}>Stop</button> : <button onClick={() => start()}>Start replay</button>}
        <span style={{ flex: 1 }} />
        <select value={mode} onChange={(e) => setMode(e.target.value as any)} title="how an uploaded clip is processed"><option value="stream">streaming (parallel VLM)</option><option value="sequential">sequential (baseline)</option></select>
        <label className="btn ghost" style={{ cursor: "pointer" }} title="'local time | zone | what the drone sees', one line per frame">Upload text frames<input type="file" accept=".txt" hidden onChange={async (e) => {
          const f = e.target.files?.[0]; if (!f) return;
          try { setIng({ stage: "starting", label: `text · ${f.name}` }); const r = await api.uploadText(f); setIng(null); const v = await api.videos(); setVideos(v); setVid(r.video_id); start(r.video_id); }
          catch (err: any) { setIng({ stage: "error", error: err.message }); } e.target.value = ""; }} /></label>
        <label className="btn ghost" style={{ cursor: "pointer" }}>Upload clip<input type="file" accept="video/mp4,video/quicktime,video/webm" hidden onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} /></label>
        <button className="ghost" onClick={() => sample("stream")}>Sample clip · streaming</button>
        <button className="ghost" onClick={() => sample("sequential")}>Sample clip · sequential</button>
      </div>
      {ing && <IngestStrip ing={ing} />}
      <div className="grid g12" style={{ marginBottom: 16 }}>
        <div className="card"><FrameView frame={frame} /></div>
        <div className="grid" style={{ gridTemplateRows: "auto 1fr" }}>
          <div className="log" ref={logRef}>{logs.length === 0 && <div className="l" style={{ color: "#8fa0bf" }}>Press “Start replay” — logs stream here.</div>}
            {logs.map((l, i) => <div key={i} className={`l ${l.sev ? "a " + l.sev : ""}`}>{l.t}  {l.text}</div>)}</div>
          <div>{alerts.slice(0, 3).map((a, i) => <div key={i} className={`toast ${a.severity}`}><div className="row" style={{ gap: 8 }}><Badge sev={a.severity} /><span className="m">{a.message}</span></div>
            <div className="r">{a.recommendation}</div></div>)}</div>
        </div>
      </div>
      {runs.length > 0 && <RunsTable runs={runs} />}
      <Tracks videoId={vid} refresh={running ? 0 : prog.i} />
      <div className="card">
        <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}><h2 style={{ margin: 0 }}>Timeline</h2>
          <span className="mono" style={{ color: "var(--muted)" }}>frame {prog.i}/{prog.total}{metrics ? ` · ${metrics.events} events · ${metrics.alerts} alerts · ${metrics.avg_rules_checked}/${metrics.total_rules} rules/event` : ""}</span></div>
        <div className="timeline"><div className="bar" style={{ width: `${prog.total ? (100 * prog.i) / prog.total : 0}%` }} />
          {marks.map((m, i) => <span key={i} className="mk" style={{ left: `${m.at * 100}%`, background: sevColor[m.sev] }} />)}</div>
      </div>
    </Page>);
}
