import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, zoneH, ZONES } from "../lib/api";
import { Thumb } from "../components/ui";

const CLIPS = ["gate_loiter_day", "fence_climb_night", "shop_street_rain", "driveway_car_night"];
type Filter = { object_type?: string; subtype?: string; zone?: string; color?: string; q?: string; night?: boolean };
const QUICK: [string, Filter][] = [
  ["People", { object_type: "person" }], ["Vehicles", { object_type: "vehicle" }], ["At the gate", { zone: "main_gate" }],
  ["Guards", { subtype: "guard" }], ["Children", { subtype: "child" }], ["Animals", { object_type: "animal" }], ["Parcels", { object_type: "package" }],
  ["After midnight", { night: true }], ["Climbing", { q: "person climbing the wall" }], ["Car tampering", { q: "person pulling a car door handle at night" }],
];
const describe = (e: any) => [e.attrs?.color, e.attrs?.make, e.attrs?.model, e.subtype ?? e.object_type, e.action && `· ${e.action}`].filter(Boolean).join(" ");

export default function Search() {
  const [videos, setVideos] = useState<any[]>([]);
  const [covers, setCovers] = useState<Record<string, any>>({});
  const [f, setF] = useState<Filter & { label?: string }>({});
  const [text, setText] = useState("");
  const [video, setVideo] = useState("");
  const [rows, setRows] = useState<any[] | null>(null);        // null = nothing asked yet: show the library

  useEffect(() => {
    api.videos().then(setVideos);
    CLIPS.forEach((id) => fetch(`/api/frames?video_id=${id}&limit=40`).then((r) => r.json())
      .then((fr) => setCovers((c) => ({ ...c, [id]: fr.find((x: any) => x.boxes?.length) ?? fr[0] }))));
  }, []);
  useEffect(() => {
    let stale = false;
    const active = f.q || f.object_type || f.subtype || f.zone || f.color || f.night || video;
    if (!active) { setRows(null); return; }
    const load = f.q ? api.search(f.q).then((r) => r.filter((x: any) => !video || x.video_id === video))
      : api.events({ object_type: f.object_type, subtype: f.subtype, zone: f.zone, color: f.color, video_id: video, limit: 1000 })
        .then((r) => (f.night ? r.filter((e) => +e.time.slice(0, 2) < 5) : r));
    load.then((r) => { if (!stale) setRows(r); });
    return () => { stale = true; };
  }, [f, video]);

  const clips = videos.filter((v) => CLIPS.includes(v.video_id)), patrols = videos.filter((v) => !CLIPS.includes(v.video_id));
  const reset = () => { setF({}); setVideo(""); setText(""); };
  const select = (k: "zone" | "color", v: string) => setF({ ...f, q: undefined, label: undefined, [k]: v || undefined });
  const group = (title: string, list: any[]) => list.length > 0 && (<>
    <h3>{title} <small>{list.length}</small></h3>
    <div className="cards">{list.slice(0, 48).map((e, i) => <Thumb key={e.event_id ?? i} image_url={e.image_url} time={e.time} zone={e.zone} boxes={e.boxes}
      text={f.q ? e.description : describe(e)} />)}</div></>);

  return (
    <div className="wide">
      <form className="searchbar" onSubmit={(e) => { e.preventDefault(); setF(text.trim() ? { q: text.trim() } : {}); }}>
        <input type="text" placeholder="Search what the drone saw" value={text} onChange={(e) => setText(e.target.value)} /><button>Search</button>
      </form>
      <div className="filters">
        {QUICK.map(([label, q]) => <button key={label} className={`chip ${f.label === label ? "on" : ""}`} onClick={() => { setText(""); setF(f.label === label ? {} : { ...q, label }); }}>{label}</button>)}
      </div>
      <div className="filters">
        <select value={f.zone ?? ""} onChange={(e) => select("zone", e.target.value)}><option value="">Any zone</option>{ZONES.map((z) => <option key={z} value={z}>{zoneH(z)}</option>)}</select>
        <select value={f.color ?? ""} onChange={(e) => select("color", e.target.value)}><option value="">Any colour</option>{["black", "blue", "green", "grey", "red", "silver", "white", "yellow"].map((c) => <option key={c}>{c}</option>)}</select>
        <select value={video} onChange={(e) => setVideo(e.target.value)}><option value="">All footage</option>{videos.map((v) => <option key={v.video_id} value={v.video_id}>{v.title || v.video_id}</option>)}</select>
        {rows !== null && <button className="ghost" onClick={reset}>Clear</button>}
      </div>
      {rows === null ? (<>
        <h3>Video clips</h3>
        <div className="cards">{clips.map((v) => <button key={v.video_id} className="pick" onClick={() => setVideo(v.video_id)}>
          <Thumb image_url={covers[v.video_id]?.image_url} boxes={covers[v.video_id]?.boxes} time={`${v.alerts} alert${v.alerts === 1 ? "" : "s"}`} text={v.title || v.video_id} /></button>)}</div>
        <h3>Text patrols</h3>
        <div className="list">{patrols.map((v) => <button key={v.video_id} onClick={() => setVideo(v.video_id)}><b>{v.title || v.video_id}</b><span>{v.frames} frames · {v.alerts} alert{v.alerts === 1 ? "" : "s"}</span></button>)}</div>
      </>) : (<>
        {video && <p><Link to={`/replay?v=${video}`}>▶ Replay this footage</Link></p>}
        {rows.length === 0 && <p className="muted">Nothing found.</p>}
        {group("From video clips", rows.filter((e) => CLIPS.includes(e.video_id)))}
        {group("From text patrols and uploads", rows.filter((e) => !CLIPS.includes(e.video_id)))}
      </>)}
    </div>);
}
