import { useEffect, useRef, useState } from "react";
import { api, FrameRef } from "../lib/api";
import { Thumb } from "./ui";

type M = { me: boolean; text: string; frames?: FrameRef[] };

const Drone = () => (
  <svg className="drone" viewBox="0 0 48 32" aria-hidden="true">
    <g stroke="currentColor" strokeWidth="2" fill="none" strokeLinecap="round">
      <path d="M3 8h14M31 8h14M10 8v5M38 8v5M10 13l9 5M38 13l-9 5M20 24l-3 5M28 24l3 5" />
      <rect x="17" y="15" width="14" height="9" rx="4" />
    </g>
    <circle cx="24" cy="19.5" r="2.2" fill="currentColor" />
  </svg>);

export default function Chat() {
  const [msgs, setMsgs] = useState<M[]>([]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => { list.current?.scrollTo(0, list.current.scrollHeight); }, [msgs, busy]);
  const ask = async () => {
    const text = q.trim(); if (!text || busy) return;
    setBusy(true); setQ(""); setMsgs((m) => [...m, { me: true, text }]);
    try { const r = await api.chat(text, msgs.map((m) => ({ me: m.me, text: m.text }))); setMsgs((m) => [...m, { me: false, text: r.answer, frames: r.frames }]); }
    catch (e: any) { setMsgs((m) => [...m, { me: false, text: "Sorry, that did not work: " + e.message }]); }
    finally { setBusy(false); }
  };
  return (
    <section className="chatbox">
      <div className="hello"><Drone /><span>HI! I am Hollow, ask me anything.</span></div>
      {msgs.length > 0 && <div className="chat" ref={list}>
        {msgs.map((m, i) => <div key={i} className={`msg ${m.me ? "me" : "bot"}`}>{m.text}
          {m.frames && m.frames.length > 0 && <div className="imgs">{m.frames.slice(0, 4).map((f) => <Thumb key={f.frame_id} image_url={f.image_url} time={f.time} zone={f.zone} boxes={f.boxes} />)}</div>}</div>)}
        {busy && <div className="msg bot muted">…</div>}
      </div>}
      <div className="ask"><input type="text" placeholder="Type a question" value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && ask()} />
        <button disabled={busy} onClick={ask}>Ask</button></div>
    </section>);
}
