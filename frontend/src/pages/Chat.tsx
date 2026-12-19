import { useRef, useState } from "react";
import { api, FrameRef } from "../lib/api";
import { Page, Thumb } from "../components/ui";

type M = { me: boolean; text: string; frames?: FrameRef[]; tools?: string[]; engine?: string };
const SUGGEST = ["What objects were in the video?", "Which cars were parked the whole time?", "Show all truck events", "What happened after midnight?", "How many times did the blue F150 come in today?", "Anything suspicious near the lobby?", "Is any child outside late at night?", "Why was the 00:04 alert raised?"];

export default function Chat({ embedded }: { embedded?: boolean }) {
  const [msgs, setMsgs] = useState<M[]>([{ me: false, text: "Ask me about anything the drone saw. I answer only from the indexed data and cite times and frame ids." }]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const ask = async (text: string) => {
    if (!text.trim() || busy) return; setBusy(true); setQ(""); setMsgs((m) => [...m, { me: true, text }]);
    try { const r = await api.chat(text, msgs.slice(1).map((m) => ({ me: m.me, text: m.text }))); setMsgs((m) => [...m, { me: false, text: r.answer, frames: r.frames, tools: r.tools, engine: r.engine }]); }
    catch (e: any) { setMsgs((m) => [...m, { me: false, text: "Error: " + e.message }]); }
    finally { setBusy(false); setTimeout(() => end.current?.scrollIntoView({ behavior: "smooth", block: "nearest" }), 50); }
  };
  const body = (<>
      <div className="row" style={{ marginBottom: 14 }}>{(embedded ? SUGGEST.slice(0, 4) : SUGGEST).map((s) => <span key={s} className="chip" onClick={() => ask(s)}>{s}</span>)}</div>
      <div className={`chat ${embedded ? "scroll" : ""}`}>{msgs.map((m, i) => <div key={i} className={`msg ${m.me ? "me" : "bot"}`}>{m.text}
        {m.frames && m.frames.length > 0 && <div className="imgs">{m.frames.map((f) => <Thumb key={f.frame_id} image_url={f.image_url} time={f.time} zone={f.zone} id={f.frame_id} text={f.description} boxes={f.boxes} />)}</div>}
        {!m.me && (m.engine || (m.tools && m.tools.length > 0)) && <div className="mono" style={{ color: "var(--muted)", marginTop: 8 }}>{m.engine ? `${m.engine} · ` : ""}{m.tools && m.tools.length ? `tools: ${m.tools.join(" → ")}` : "no tools"}</div>}</div>)}<div ref={end} /></div>
      <div className="row" style={{ marginTop: 18 }}><input style={{ flex: 1 }} placeholder="Ask about the patrol…" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && ask(q)} />
        <button disabled={busy} onClick={() => ask(q)}>Ask</button></div>
  </>);
  if (embedded) return <div className="card"><h2>Ask the agent</h2>{body}</div>;
  return <Page title="Ask the Agent" sub="A tool-using analyst over the index: typed queries only, no free-form SQL, and “not found” instead of guessing.">{body}</Page>;
}
