import { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { Badge, FrameView, Page } from "../components/ui";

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
  const [up, setUp] = useState<any>(null);
  const es = useRef<EventSource | null>(null);
  const logRef = useRef<HTMLDivElement>(null);
  useEffect(() => { api.videos().then(setVideos); return () => es.current?.close(); }, []);
  useEffect(() => { logRef.current?.scrollTo(0, logRef.current.scrollHeight); }, [logs]);

  const start = (v = vid, sp = speed) => {
    es.current?.close(); setLogs([]); setAlerts([]); setMarks([]); setFrame(null); setProg({ i: 0, total: 0 }); setRunning(true);
    const e = new EventSource(`/api/replay/stream?video_id=${v}&speed=${sp}`); es.current = e;
    e.onmessage = (m) => {
      const d: Msg = JSON.parse(m.data);
      if (d.type === "frame") {
        setFrame(d.frame); setProg({ i: d.i + 1, total: d.total }); setMetrics(d.metrics);
        setLogs((l) => [...l, ...d.logs.map((t: string) => ({ t: d.time, text: t })), ...d.alerts.map((a: any) => ({ t: a.time, text: `ALERT ${a.message}`, sev: a.severity }))]);
        if (d.alerts.length) { setAlerts((x) => [...d.alerts.filter((a: any) => !a.is_info), ...x].slice(0, 8)); setMarks((x) => [...x, ...d.alerts.map((a: any) => ({ at: (d.i + 1) / d.total, sev: a.severity }))]); }
      } else if (d.type === "end") { setMetrics(d.metrics); setRunning(false); e.close(); }
    };
    e.onerror = () => { setRunning(false); e.close(); };
  };
  const stop = () => { es.current?.close(); setRunning(false); };

  const upload = async (f: File) => {
    const fd = new FormData(); fd.append("file", f); setUp({ stage: "uploading" });
    const r = await fetch("/api/ingest/clip", { method: "POST", body: fd }); if (!r.ok) { setUp({ stage: "error", error: await r.text() }); return; }
    const { job_id, video_id } = await r.json();
    const e = new EventSource(`/api/ingest/${job_id}/stream`);
    e.onmessage = (m) => { const d = JSON.parse(m.data); setUp(d); if (d.stage === "done" || d.stage === "error") { e.close(); api.videos().then(setVideos); setVid(video_id); } };
  };
  const pct = up?.sampled ? Math.round(100 * ((up.described ?? 0) + (up.stage === "done" ? 0 : 0)) / Math.max(up.kept ?? up.sampled, 1)) : 0;
  const sevColor: Record<string, string> = { critical: "var(--critical)", high: "var(--high)", medium: "var(--medium)", low: "var(--low)" };

  return (
    <Page title="Live Replay" sub="Cached frames stream through a fresh tracker and rule engine — same code path as live and as backtests.">
      <div className="card row" style={{ marginBottom: 16 }}>
        <select value={vid} onChange={(e) => setVid(e.target.value)}>{videos.map((v) => <option key={v.video_id} value={v.video_id}>{v.title || v.video_id} ({v.frames} frames)</option>)}</select>
        <select value={speed} onChange={(e) => setSpeed(+e.target.value)}>{[1, 2, 4, 8].map((s) => <option key={s} value={s}>{s}× speed</option>)}</select>
        {running ? <button onClick={stop}>Stop</button> : <button onClick={() => start()}>Start replay</button>}
        <span style={{ flex: 1 }} />
        <label className="btn ghost" style={{ cursor: "pointer" }}>Upload clip<input type="file" accept="video/mp4,video/*" hidden onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} /></label>
        {up && <div style={{ minWidth: 240 }}><div style={{ fontSize: 12 }}>{up.stage === "done" ? `done · ${up.kept}/${up.sampled} frames described · ${up.vlm_calls_saved_pct}% saved` : up.stage === "error" ? `error: ${up.error}` : `${up.stage}… sampled ${up.sampled ?? 0} · kept ${up.kept ?? 0} · alerts ${up.alerts ?? 0}`}</div>
          <div className="progress"><i style={{ width: `${up.stage === "done" ? 100 : pct}%` }} /></div></div>}
      </div>
      <div className="grid g12" style={{ marginBottom: 16 }}>
        <div className="card"><FrameView frame={frame} /></div>
        <div className="grid" style={{ gridTemplateRows: "auto 1fr" }}>
          <div className="log" ref={logRef}>{logs.length === 0 && <div className="l" style={{ color: "#8fa0bf" }}>Press “Start replay” — logs stream here.</div>}
            {logs.map((l, i) => <div key={i} className={`l ${l.sev ? "a " + l.sev : ""}`}>{l.t}  {l.text}</div>)}</div>
          <div>{alerts.slice(0, 3).map((a, i) => <div key={i} className={`toast ${a.severity}`}><div className="row" style={{ gap: 8 }}><Badge sev={a.severity} /><span className="m">{a.message}</span></div>
            <div className="r">{a.recommendation}</div></div>)}</div>
        </div>
      </div>
      <div className="card">
        <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}><h2 style={{ margin: 0 }}>Timeline</h2>
          <span className="mono" style={{ color: "var(--muted)" }}>frame {prog.i}/{prog.total}{metrics ? ` · ${metrics.events} events · ${metrics.alerts} alerts · ${metrics.avg_rules_checked}/${metrics.total_rules} rules/event` : ""}</span></div>
        <div className="timeline"><div className="bar" style={{ width: `${prog.total ? (100 * prog.i) / prog.total : 0}%` }} />
          {marks.map((m, i) => <span key={i} className="mk" style={{ left: `${m.at * 100}%`, background: sevColor[m.sev] }} />)}</div>
      </div>
    </Page>);
}
