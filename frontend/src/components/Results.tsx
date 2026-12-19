import type { Run } from "../lib/useRun";
import { Badge, FrameView } from "./ui";

export const Summary = ({ run }: { run: Run }) => (
  <section className="summary"><h3>AI summary</h3><p>{run.summary || (run.running ? "Writing…" : "Appears after a run.")}</p></section>);

export const Video = ({ run }: { run: Run }) => (
  <section className="card">
    <h3>Detection {run.total > 0 && <small>frame {run.i} / {run.total}</small>}</h3>
    {run.frame ? <FrameView frame={run.frame} /> : <div className="frame empty">{run.status || (run.running ? "Starting…" : "No video yet")}</div>}
    <div className="progress"><i style={{ width: `${run.total ? (100 * run.i) / run.total : 0}%` }} /></div>
    {run.frame && run.status && <p className="err">{run.status}</p>}
  </section>);

export const Alerts = ({ run }: { run: Run }) => (
  <section className="card">
    <h3>Alerts {run.alerts.length > 0 && <small>{run.alerts.length}</small>}</h3>
    {run.alerts.length === 0 && <p className="muted">No alerts.</p>}
    {run.alerts.slice(0, 12).map((a, i) => <div key={i} className={`toast ${a.severity}`}>
      <div className="row"><Badge sev={a.severity} /><b>{a.message}</b></div>{a.recommendation && <div className="muted">{a.recommendation}</div>}</div>)}
  </section>);
