import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import Chat from "./Chat";
import Rules from "./Rules";

/** Home: upload footage, add a rule, ask the agent. Uploads hand over to the Replay tab, which shows the live progress. */
function UploadCard() {
  const go = useNavigate();
  const [msg, setMsg] = useState("");
  const [over, setOver] = useState(false);
  const send = async (f?: File | null) => {
    if (!f) return;
    setMsg(`Uploading ${f.name}…`);
    try {
      if (f.name.toLowerCase().endsWith(".txt")) { const r = await api.uploadText(f); go("/replay", { state: { video_id: r.video_id } }); return; }
      const fd = new FormData(); fd.append("file", f); fd.append("mode", "stream");
      const r = await fetch("/api/ingest/clip", { method: "POST", body: fd });
      const body = await r.json().catch(() => ({ detail: r.statusText }));
      if (!r.ok) throw new Error(String(body.detail));
      go("/replay", { state: { job_id: body.job_id, video_id: body.video_id, label: `stream · ${f.name}` } });
    } catch (e: any) { setMsg("Could not upload: " + e.message); }
  };
  return (
    <div className="card"><h2>Upload a clip</h2>
      <label className={`drop ${over ? "over" : ""}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); send(e.dataTransfer.files[0]); }}>
        <b>Drop a video here, or click to choose</b><span>.mp4 · .mov · .webm — or a .txt patrol: “time | zone | what the drone sees”</span>
        <input type="file" hidden accept="video/mp4,video/quicktime,video/webm,.txt" onChange={(e) => { send(e.target.files?.[0]); e.target.value = ""; }} />
      </label>
      {msg && <p className={msg.startsWith("Could") ? "err" : ""} style={{ marginBottom: 0 }}>{msg}</p>}
      <p style={{ marginBottom: 0 }}><Link className="quiet" to="/replay">No footage? Replay a recorded patrol →</Link></p>
    </div>);
}

export default function Dashboard() {
  return (
    <div className="dash">
      <div className="grid"><UploadCard /><Rules embedded /></div>
      <Chat embedded />
    </div>);
}
