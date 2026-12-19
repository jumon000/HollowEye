import { useEffect, useState } from "react";
import { api, Ev, ZONES, zoneH } from "../lib/api";
import { Page, Thumb } from "../components/ui";

export default function Search() {
  const [f, setF] = useState({ object_type: "", zone: "", color: "", video_id: "" });
  const [after, setAfter] = useState(false);
  const [rows, setRows] = useState<Ev[]>([]);
  const [sem, setSem] = useState<any[] | null>(null);
  const [q, setQ] = useState("");
  const [videos, setVideos] = useState<any[]>([]);
  const [title, setTitle] = useState("All events");
  const run = (o = f, midnight = after) => { setSem(null); api.events({ ...o }).then((r) => setRows(midnight ? r.filter((e) => +e.time.slice(0, 2) < 5) : r)); };
  useEffect(() => { api.videos().then(setVideos); run(); }, []);
  const chip = (label: string, o: typeof f, midnight = false) => () => { setF(o); setAfter(midnight); setTitle(label); run(o, midnight); };
  const set = (k: string, v: string) => { const n = { ...f, [k]: v }; setF(n); setTitle("Filtered events"); run(n); };
  return (
    <Page title="Indexed Frames" sub="Every frame is stored with its time, zone and detected objects. Query by time, object, colour — or by meaning.">
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="row" style={{ marginBottom: 12 }}>
          <span className="chip" onClick={chip("All truck events", { ...f, object_type: "", zone: "", color: "", video_id: "", ...{ subtype: "pickup" } } as any)}>All truck events</span>
          <span className="chip" onClick={chip("After midnight", { object_type: "", zone: "", color: "", video_id: "" }, true)}>After midnight</span>
          <span className="chip" onClick={chip("People at the gate", { object_type: "person", zone: "main_gate", color: "", video_id: "" })}>People at the gate</span>
          <span className="chip" onClick={chip("Anything blue", { object_type: "", zone: "", color: "blue", video_id: "" })}>Anything blue</span>
          <span className="chip" onClick={chip("All events", { object_type: "", zone: "", color: "", video_id: "" })}>Reset</span></div>
        <div className="row">
          <select value={f.object_type} onChange={(e) => set("object_type", e.target.value)}><option value="">any object</option>{["person", "vehicle", "animal", "package", "drone"].map((o) => <option key={o}>{o}</option>)}</select>
          <select value={f.zone} onChange={(e) => set("zone", e.target.value)}><option value="">any zone</option>{ZONES.map((z) => <option key={z} value={z}>{zoneH(z)}</option>)}</select>
          <select value={f.color} onChange={(e) => set("color", e.target.value)}><option value="">any colour</option>{["blue", "red", "white", "black", "silver", "grey", "green", "yellow"].map((c) => <option key={c}>{c}</option>)}</select>
          <select value={f.video_id} onChange={(e) => set("video_id", e.target.value)}><option value="">all videos</option>{videos.map((v) => <option key={v.video_id}>{v.video_id}</option>)}</select>
          <span style={{ flex: 1 }} />
          <input placeholder="Semantic search, e.g. suspicious van garden" style={{ width: 320 }} value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && api.search(q).then((r) => { setSem(r); setTitle(`Semantic: “${q}”`); })} />
          <button onClick={() => api.search(q).then((r) => { setSem(r); setTitle(`Semantic: “${q}”`); })}>Search</button></div>
      </div>
      <h2>{title} <span className="mono" style={{ color: "var(--muted)" }}>· {sem ? sem.length : rows.length} result(s)</span></h2>
      <div className="grid g4">
        {sem ? sem.map((r) => <Thumb key={r.frame_id} image_url={r.image_url} time={r.time} zone={r.zone} id={r.frame_id} boxes={r.boxes} text={`${r.description}  (score ${r.score})`} />)
          : rows.map((e) => <Thumb key={e.event_id} image_url={e.image_url} time={e.time} zone={e.zone} id={e.frame_id} boxes={e.boxes} text={`${["color", "make", "model"].map((k) => e.attrs[k]).filter(Boolean).join(" ")} ${e.subtype ?? e.object_type}${e.action ? " · " + e.action : ""} — ${e.track_id}`} />)}
      </div>
    </Page>);
}
