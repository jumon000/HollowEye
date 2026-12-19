import { useEffect, useState } from "react";

/** The digital eye: blinks once, then hands over to the dashboard. */
export function Eye({ size }: { size?: number }) {
  return (
    <svg viewBox="0 0 240 140" width={size} height={size ? (size * 140) / 240 : undefined} aria-hidden="true">
      <g className="lid" fill="none" stroke="#7fe3a8">
        <path d="M10 70 Q120 -24 230 70 Q120 164 10 70 Z" strokeWidth="5" strokeLinejoin="round" />
        <g className="iris">
          <circle cx="120" cy="70" r="38" strokeWidth="4" strokeDasharray="14 6" />
          <circle cx="120" cy="70" r="26" strokeWidth="2" stroke="#e9e3cb" />
          <circle cx="120" cy="70" r="11" fill="#e9e3cb" stroke="none" />
          <rect x="125" y="60" width="7" height="7" fill="#7fe3a8" stroke="none" />
        </g>
        <path d="M30 70 H62 M178 70 H210" strokeWidth="2" strokeDasharray="3 5" />
      </g>
    </svg>);
}

export default function Splash({ onDone }: { onDone: () => void }) {
  const [out, setOut] = useState(false);
  useEffect(() => { const a = setTimeout(() => setOut(true), 2700); return () => clearTimeout(a); }, []);
  useEffect(() => { if (!out) return; const b = setTimeout(onDone, 450); return () => clearTimeout(b); }, [out]);
  return (
    <div className={`splash ${out ? "out" : ""}`} onClick={() => setOut(true)} role="button" aria-label="Enter HollowEye">
      <Eye /><h1>HOLLOW EYE</h1><small>drone security analyst</small>
    </div>);
}
