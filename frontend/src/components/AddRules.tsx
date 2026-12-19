import { useState } from "react";
import { api } from "../lib/api";

/** One collapsed tab: write a rule, check it against past footage, add it. */
export default function AddRules() {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [checked, setChecked] = useState<any>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const attempt = async (fn: () => Promise<void>) => { setBusy(true); setMsg(null); try { await fn(); } catch (e: any) { setMsg({ ok: false, text: e.message }); } finally { setBusy(false); } };
  const check = () => attempt(async () => {
    const c = await api.compile(text);
    if (!c.validation?.valid) { setMsg({ ok: false, text: c.validation?.errors?.join("; ") || "I could not understand that rule." }); return; }
    const bt = await api.backtest(c.spec);
    setChecked({ ...c, hits: bt.count });
  });
  const add = () => attempt(async () => { await api.activate(checked.spec, text); setChecked(null); setText(""); setMsg({ ok: true, text: "Rule added." }); });
  return (
    <section className="card">
      <button className="tab" aria-expanded={open} onClick={() => setOpen(!open)}><span>Add rules</span><span>{open ? "−" : "+"}</span></button>
      {open && <div className="rulebody">
        <textarea rows={2} placeholder="Alert if no guard is at the main gate for 20 minutes" value={text} onChange={(e) => { setText(e.target.value); setChecked(null); setMsg(null); }} />
        {checked && <p>{checked.interpretation}<br /><span className="muted">Would have fired {checked.hits} time{checked.hits === 1 ? "" : "s"} on past footage.</span></p>}
        <div className="row">
          {checked ? <button disabled={busy} onClick={add}>Add rule</button> : <button disabled={busy || !text.trim()} onClick={check}>{busy ? "Checking…" : "Check rule"}</button>}
          <label className="btn ghost">Upload file (.yaml)<input type="file" accept=".yaml,.yml" hidden onChange={(e) => {
            const f = e.target.files?.[0]; e.target.value = ""; if (!f) return;
            attempt(async () => { const r = await api.uploadRules(f); const bad = r.results.filter((x: any) => !x.ok).flatMap((x: any) => x.errors || []);
              setMsg({ ok: !bad.length, text: `${r.activated} of ${r.uploaded} rules added. ${bad.join("; ")}` }); });
          }} /></label>
        </div>
        {msg && <p className={msg.ok ? "okc" : "err"}>{msg.text}</p>}
      </div>}
    </section>);
}
