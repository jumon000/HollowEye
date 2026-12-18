import { ReactNode } from "react";
import { RESTRICTED, ZONES, zoneH } from "../lib/api";

export const Badge = ({ sev, info }: { sev: string; info?: boolean | number }) => <span className={`badge ${info ? "info" : sev}`}>{info ? "info" : sev}</span>;
export const Kpi = ({ label, value, note, navy }: { label: string; value: ReactNode; note?: string; navy?: boolean }) => (
  <div className={`card kpi ${navy ? "navy" : ""}`}><span className="l">{label}</span><span className="v">{value}</span>{note && <span className="n">{note}</span>}</div>);
export const Page = ({ title, sub, children }: { title: string; sub?: string; children: ReactNode }) => (<><h1>{title}</h1><p className="sub">{sub}</p>{children}</>);

export function ZoneMap({ zone }: { zone?: string | null }) {
  return <div className="zonemap">{ZONES.map((z) => <div key={z} className={`${z === zone ? "on" : ""} ${RESTRICTED.includes(z) ? "restricted" : ""}`}>{zoneH(z)}</div>)}</div>;
}

export function FrameView({ frame, caption }: { frame: { image_url?: string | null; zone?: string | null; time?: string; alt_m?: number | null; description?: string | null } | null; caption?: boolean }) {
  if (!frame) return <div className="frame"><div className="ov top"><span className="pill">waiting for first frame…</span></div></div>;
  return (<>
    <div className="frame">
      {frame.image_url ? <img src={frame.image_url} alt={frame.description ?? "frame"} /> : <ZoneMap zone={frame.zone} />}
      <div className="ov top"><span className="pill">{zoneH(frame.zone)}</span><span className="pill">{frame.time}</span></div>
      <div className="ov bot"><span className="pill">alt {frame.alt_m ?? "—"} m</span><span className="pill">{frame.image_url ? "video frame" : "text-sim frame"}</span></div>
    </div>
    {caption !== false && <div className="caption">{frame.description}</div>}
  </>);
}

export function Thumb({ image_url, time, zone, text, id }: { image_url?: string | null; time?: string; zone?: string | null; text?: string | null; id?: number }) {
  return (<div className="thumb"><div className="im">{image_url ? <img src={image_url} alt="" /> : zoneH(zone)}</div>
    <div className="tx"><span className="t">{time} · {zoneH(zone)}{id ? ` · #${id}` : ""}</span>{text}</div></div>);
}
