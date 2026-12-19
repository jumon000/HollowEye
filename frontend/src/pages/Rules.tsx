import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { Badge, Page } from "../components/ui";

const IDEAS = ["Alert if no guard is at the main gate for 20 minutes", "Alert if the guard is missing from the gate for 10 minutes at night",
  "Alert if a person stays in the basement for more than 10 minutes at night", "Alert if any vehicle is in the garden at night"];

export default function Rules({ embedded }: { embedded?: boolean }) {
  const [rules, setRules] = useState<any[]>([]);
  const [text, setText] = useState("Alert if any vehicle is in the garden at night");
  const [c, setC] = useState<any>(null);
  const [bt, setBt] = useState<any>(null);
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const load = () => api.rules().then(setRules);
  useEffect(() => { load(); }, []);
  const compile = async () => { setBusy(true); setBt(null); setMsg(""); try { setC(await api.compile(text)); } finally { setBusy(false); } };
  const backtest = async () => { setBusy(true); try { setBt(await api.backtest(c.spec)); } finally { setBusy(false); } };
  const activate = async () => { try { const r = await api.activate(c.spec, text); setMsg(`Activated ${r.rule_id} v${r.version} — ${r.backtest_count} historical hit(s). Replay a video to see it fire.`); setC(null); setBt(null); load(); } catch (e: any) { setMsg("Could not activate: " + e.message); } };
  const v = c?.validation;
  const yamlUpload = (
          <label className={embedded ? "btn ghost" : "btn"} style={{ cursor: "pointer", display: "inline-block" }}>Upload rules (.yaml)<input type="file" accept=".yaml,.yml" hidden onChange={async (e) => {
            const f = e.target.files?.[0]; if (!f) return; setMsg("");
            try { const r = await api.uploadRules(f); setMsg(`Uploaded ${r.uploaded} rule(s), activated ${r.activated}.` + r.results.filter((x: any) => !x.ok).map((x: any) => ` ${x.rule_id ?? "?"}: ${(x.errors || []).join("; ")}`).join("")); load(); }
            catch (err: any) { setMsg("Could not upload: " + err.message); } e.target.value = ""; }} /></label>
  );
  const composer = (
        <div className="card"><h2>New rule</h2>
          <div className="row" style={{ marginBottom: 8, gap: 6 }}>{IDEAS.map((s) => <span key={s} className="chip" onClick={() => { setText(s); setC(null); setBt(null); setMsg(""); }}>{s}</span>)}</div>
          <textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} />
          <div className="row" style={{ marginTop: 10 }}><button disabled={busy} onClick={compile}>Compile</button>
            {c && v?.valid && <button className="ghost" disabled={busy} onClick={backtest}>Backtest</button>}
            {bt && !bt.error && <button disabled={busy} onClick={activate}>Activate</button>}
            <span className="mono" style={{ color: "var(--muted)" }}>compiler: {c?.source ?? "—"}</span></div>
          {msg && <p className={msg.startsWith("Could") ? "err" : "okc"}>{msg}</p>}
          {c && <>
            <p style={{ marginBottom: 4 }}><b>Interpretation:</b> {c.interpretation}</p>
            {v && <p className={v.valid ? "okc" : "err"} style={{ margin: "4px 0" }}>{v.valid ? "✓ valid" : "✗ " + v.errors.join("; ")}{v.warnings?.length ? <span className="warn"> · {v.warnings.join("; ")}</span> : null}</p>}
            <pre>{JSON.stringify(c.spec, null, 2)}</pre></>}
          {bt && <div><h2>Backtest: {bt.count} hit(s) on stored frames</h2>
            {bt.hits?.slice(0, 6).map((h: any, i: number) => <div key={i} className="mono" style={{ padding: "3px 0" }}>{h.video_id} · {h.time} · {h.message} <span style={{ color: "var(--muted)" }}>— {h.description}</span></div>)}
            {bt.count === 0 && <p style={{ color: "var(--muted)" }}>No historical hits — safe to activate, nothing would have fired.</p>}</div>}
          {embedded && <div className="row" style={{ marginTop: 12 }}>{yamlUpload}<Link className="quiet" to="/rules">all {rules.length} rules →</Link></div>}
        </div>
  );
  if (embedded) return composer;
  return (
    <Page title="Rules" sub="Write a rule in English → compiled and validated → backtested on stored frames → activated as a new version, hot-loaded without a restart.">
      <div className="grid g12" style={{ marginBottom: 16 }}>
        {composer}
        <div className="card flat"><h2>Upload a rules file</h2>
          <p style={{ color: "var(--muted)", marginTop: 0 }}>YAML list in the same format as <span className="mono">inputs/rules/default_rules.yaml</span>. Each rule is validated, backtested and activated as a new version.</p>
          {yamlUpload}
          <h2 style={{ marginTop: 18 }}>How a rule goes live</h2>
          <ol style={{ margin: 0, paddingLeft: 18, lineHeight: 1.9 }}><li><b>Compile</b> English → rule spec (LLM if configured, else keyword compiler)</li><li><b>Validate</b> schema, vocabulary, duplicates/overlaps</li>
            <li><b>Backtest</b> replay stored frames through a sandboxed engine with only this rule</li><li><b>Activate</b> new version stored, old one disabled, rule hot-loaded</li></ol>
          <p style={{ color: "var(--muted)" }}>Try: “alert if a person stays in the basement for more than 10 minutes at night”.</p></div>
      </div>
      <div className="card" style={{ padding: 4 }}><table><thead><tr><th>Rule</th><th>Where / when</th><th>Severity</th><th>Status</th><th>Alerts fired</th><th /></tr></thead>
        <tbody>{rules.map((r) => <tr key={r.rule_id}><td><b>{r.spec.name || r.rule_id}</b><div className="mono" style={{ color: "var(--muted)" }}>{r.rule_id} · v{r.version}</div></td>
          <td className="mono">{r.spec.on.object_type} @ {Array.isArray(r.spec.on.zone) ? r.spec.on.zone.join(", ") : r.spec.on.zone}{r.spec.active ? ` · ${r.spec.active}` : ""}</td>
          <td><Badge sev={r.spec.severity} /></td><td><span className={`badge ${r.status === "active" ? "status" : "off"}`}>{r.status}</span></td><td className="mono">{r.alerts}</td>
          <td>{r.status === "active" && <button className="ghost" onClick={() => api.disable(r.rule_id).then(load)}>Disable</button>}</td></tr>)}</tbody></table></div>
    </Page>);
}
