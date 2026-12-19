import { useState } from "react";
import AddRules from "../components/AddRules";
import Chat from "../components/Chat";
import { Alerts, Summary, Video } from "../components/Results";
import { useRun } from "../lib/useRun";

function Upload({ onFile }: { onFile: (f: File) => void }) {
  const [open, setOpen] = useState(false);                     // hover opens it with a mouse, a tap opens it on touch screens
  const pick = (label: string, hint: string, accept: string) => (
    <label><b>{label}</b><span>{hint}</span>
      <input type="file" hidden accept={accept} onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) { setOpen(false); onFile(f); } }} /></label>);
  return (
    <div className={`upload ${open ? "open" : ""}`} onMouseLeave={() => setOpen(false)}>
      <button className="uploadbtn" onClick={() => setOpen(!open)}>⬆ Upload</button>
      <div className="choices">{pick("Video clip", ".mp4 · .mov · .webm", "video/mp4,video/quicktime,video/webm")}{pick("Text frames", ".txt", ".txt")}</div>
    </div>);
}

export default function Detection() {
  const { run, upload } = useRun();
  return (
    <div className="column">
      <p className="guide">Upload a video clip or text frames and add your rules to see what Hollow detects.<br />Then ask Hollow anything about what it saw.</p>
      <Chat />
      <h2>Test detection</h2>
      <Upload onFile={upload} />
      <AddRules />
      <Summary run={run} />
      <Video run={run} />
      <Alerts run={run} />
    </div>);
}
