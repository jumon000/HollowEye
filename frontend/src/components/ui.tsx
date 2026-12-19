import { useState } from "react";
import { Box, RESTRICTED, ZONES, zoneH } from "../lib/api";

const BOX_COL: Record<string, string> = { person: "#e74c3c", vehicle: "#3498db", animal: "#2ecc71", package: "#f1c40f" };
/** Detector boxes over an image shown with object-fit: cover. The SVG uses the image's natural size as its viewBox with
 *  preserveAspectRatio="slice", so it is cropped exactly like the image and the boxes stay aligned. */
export function BoxedImg({ src, alt, boxes, labels = true }: { src: string; alt?: string; boxes?: Box[]; labels?: boolean }) {
  const [nat, setNat] = useState<[number, number] | null>(null);
  const show = boxes && boxes.length > 0 && nat;
  return (<>
    <img src={src} alt={alt ?? ""} onLoad={(e) => setNat([e.currentTarget.naturalWidth, e.currentTarget.naturalHeight])} />
    {show && <svg className="boxes" viewBox={`0 0 ${nat![0]} ${nat![1]}`} preserveAspectRatio="xMidYMid slice">
      {boxes!.map((b, i) => {
        const [W, H] = nat!; const [x1, y1, x2, y2] = b.bbox; const c = BOX_COL[b.type ?? ""] ?? "#f5f1e8"; const sw = Math.max(2, W / 400);
        return <g key={i}><rect x={x1 * W} y={y1 * H} width={(x2 - x1) * W} height={(y2 - y1) * H} fill={b.hi ? "rgba(255,214,10,.12)" : "none"} stroke={b.hi ? "#ffd60a" : c} strokeWidth={b.hi ? sw * 1.6 : sw} rx={sw} />
          {labels && b.label && <text x={x1 * W + sw} y={Math.max(y1 * H - sw * 2, W / 70)} fontSize={W / 70} fill="#fff" stroke="#08150f" strokeWidth={W / 700} paintOrder="stroke" fontFamily="ui-monospace, monospace">{b.label}{b.track ? ` · ${b.track}` : ""}</text>}</g>;
      })}</svg>}
  </>);
}

export const Badge = ({ sev, info }: { sev: string; info?: boolean | number }) => <span className={`badge ${info ? "info" : sev}`}>{info ? "info" : sev}</span>;
export function ZoneMap({ zone }: { zone?: string | null }) {
  return <div className="zonemap">{ZONES.map((z) => <div key={z} className={`${z === zone ? "on" : ""} ${RESTRICTED.includes(z) ? "restricted" : ""}`}>{zoneH(z)}</div>)}</div>;
}

export function FrameView({ frame, caption }: { frame: { image_url?: string | null; zone?: string | null; time?: string; alt_m?: number | null; description?: string | null; boxes?: Box[] } | null; caption?: boolean }) {
  if (!frame) return <div className="frame"><div className="ov top"><span className="pill">waiting for first frame…</span></div></div>;
  return (<>
    <div className="frame">
      {frame.image_url ? <BoxedImg src={frame.image_url} alt={frame.description ?? "frame"} boxes={frame.boxes} /> : <ZoneMap zone={frame.zone} />}
      <div className="ov top"><span className="pill">{zoneH(frame.zone)}</span><span className="pill">{frame.time}</span></div>
    </div>
    {caption !== false && <div className="caption">{frame.description}</div>}
  </>);
}

export function Thumb({ image_url, time, zone, text, id, boxes }: { image_url?: string | null; time?: string; zone?: string | null; text?: string | null; id?: number; boxes?: Box[] }) {
  return (<div className="thumb"><div className="im">{image_url ? <BoxedImg src={image_url} boxes={boxes} labels={false} /> : zoneH(zone)}</div>
    <div className="tx"><span className="t">{[time, zoneH(zone), id && `#${id}`].filter(Boolean).join(" · ")}</span>{text}</div></div>);
}

