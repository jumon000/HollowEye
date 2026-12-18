import { Fragment, useEffect, useState } from "react";
import { Alert, api, Ev, zoneH } from "../lib/api";
import { Badge, Page, Thumb } from "../components/ui";

export default function Alerts() {
  const [all, setAll] = useState<Alert[]>([]);
  const [sev, setSev] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  const [hist, setHist] = useState<Ev[]>([]);
  useEffect(() => { api.alerts({}).then(setAll); }, []);
  const rows = all.filter((a) => !sev || a.severity === sev || (sev === "info" && a.is_info)).slice().reverse();
  const toggle = (a: Alert) => { if (open === a.alert_id) return setOpen(null); setOpen(a.alert_id); setHist([]); if (a.track_id) api.events({ video_id: a.video_id }).then((e) => setHist(e.filter((x) => x.track_id === a.track_id))); };
  return (
    <Page title="Alerts" sub="Rule alerts, anomaly alerts and low-priority info notes — each with the reasoning and a recommended action.">
      <div className="row" style={{ marginBottom: 14 }}>{["", "critical", "high", "medium", "low", "info"].map((s) => <span key={s} className={`chip ${sev === s ? "on" : ""}`} onClick={() => setSev(s)}>{s || "all"}</span>)}
        <span className="mono" style={{ color: "var(--muted)" }}>{rows.length} shown</span></div>
      <div className="card" style={{ padding: 4 }}><table>
        <thead><tr><th>Severity</th><th>Time</th><th>Alert</th><th>Source</th><th>Video</th></tr></thead>
        <tbody>{rows.map((a) => <Fragment key={a.alert_id}>
          <tr className="click" onClick={() => toggle(a)}><td><Badge sev={a.severity} info={a.is_info} /></td><td className="t">{a.time}</td><td><b>{a.message}</b></td>
            <td className="mono">{a.rule_id ? `rule · ${a.rule_id}` : "anomaly layer"}</td><td className="mono">{a.video_id}</td></tr>
          {open === a.alert_id && <tr className="detail"><td colSpan={5}><div className="grid g2">
            <div><Thumb image_url={a.image_url} time={a.time} zone={a.zone} text={a.frame_description} id={a.frame_id ?? undefined} /></div>
            <div className="kv">
              <b>Recommendation</b><span>{a.recommendation}</span>
              <b>Reasoning</b><span>{a.reasoning ? <>{a.reasoning} <span className="mono" style={{ color: "var(--muted)" }}>({a.reasoning_source})</span></> : "Matched the rule's conditions directly (no escalation needed for this severity)."}</span>
              <b>Track</b><span className="mono">{a.track_id ?? "—"}</span>
              <b>Track history</b><span className="mono">{hist.length ? hist.map((h) => `${h.time} ${zoneH(h.zone)}${h.action ? " (" + h.action + ")" : ""}`).join(" → ") : "…"}</span>
              <b>Rule</b><span className="mono">{a.rule_id ? `${a.rule_id} v${a.rule_version}` : "statistical baseline"}</span>
            </div></div></td></tr>}
        </Fragment>)}</tbody></table></div>
    </Page>);
}
