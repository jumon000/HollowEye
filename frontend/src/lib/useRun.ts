import { useEffect, useRef, useState } from "react";
import { api } from "./api";

export type Run = { videoId: string; frame: any; i: number; total: number; alerts: any[]; running: boolean; status: string; summary: string };
const EMPTY: Run = { videoId: "", frame: null, i: 0, total: 0, alerts: [], running: false, status: "", summary: "" };

/** One detection run, fed by the replay stream or a live ingest job. */
export function useRun() {
  const [run, setRun] = useState<Run>(EMPTY);
  const es = useRef<EventSource | null>(null);
  const token = useRef(0);                                     // ignores answers that belong to an earlier run
  useEffect(() => () => { token.current++; es.current?.close(); }, []);

  const loadSummary = (videoId: string, t: number) => api.summary().then((all) => {
    if (t === token.current) setRun((r) => ({ ...r, summary: all.find((s) => s.video_id === videoId)?.summary ?? "" }));
  }).catch(() => {});
  const begin = (patch: Partial<Run>) => { es.current?.close(); setRun({ ...EMPTY, ...patch }); return ++token.current; };
  const listen = (url: string, videoId: string, t: number) => {
    const e = new EventSource(url); es.current = e;
    const finish = (status = "") => { e.close(); setRun((r) => ({ ...r, running: false, status })); };
    e.onmessage = (m) => {
      const d = JSON.parse(m.data);
      if (d.type === "frame") setRun((r) => ({ ...r, frame: d.frame, i: d.i + 1, status: "",
        total: d.total ?? Math.max(d.metrics?.kept ?? 0, d.i + 1), alerts: [...d.alerts.filter((a: any) => !a.is_info).reverse(), ...r.alerts] }));
      else if (d.type === "end" || d.type === "done") { finish(); loadSummary(videoId, t); }
      else if (d.type === "failed") finish("Could not process: " + d.error);
    };
    e.onerror = () => finish();
  };
  const replay = (videoId: string) => {
    const t = begin({ videoId, running: true });
    listen(`/api/replay/stream?video_id=${encodeURIComponent(videoId)}&speed=2`, videoId, t);
    loadSummary(videoId, t);
  };
  const upload = async (file: File) => {
    const t = begin({ running: true, status: `Uploading ${file.name}…` });
    try {
      if (file.name.toLowerCase().endsWith(".txt")) {
        const r = await api.uploadText(file);
        if (t === token.current) { localStorage.setItem("he-last", r.video_id); replay(r.video_id); }
        return;
      }
      const fd = new FormData(); fd.append("file", file); fd.append("mode", "stream");
      const res = await fetch("/api/ingest/clip", { method: "POST", body: fd });
      const body = await res.json().catch(() => ({ detail: res.statusText }));
      if (!res.ok) throw new Error(String(body.detail));
      if (t !== token.current) return;
      localStorage.setItem("he-last", body.video_id);
      setRun((r) => ({ ...r, videoId: body.video_id, status: "Looking at the first frames…" }));
      listen(`/api/ingest/${body.job_id}/stream`, body.video_id, t);
    } catch (e: any) { if (t === token.current) setRun((r) => ({ ...r, running: false, status: "Could not upload: " + e.message })); }
  };
  const stop = () => { token.current++; es.current?.close(); setRun((r) => ({ ...r, running: false })); };
  return { run, replay, upload, stop };
}
