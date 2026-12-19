import { useState } from "react";
import AddRules from "../components/AddRules";
import Chat from "../components/Chat";
import { Alerts, Summary, Video } from "../components/Results";
import { useRun } from "../lib/useRun";

/** Two matching buttons on one line. Upload offers two choices; Add rules opens the composer underneath. */
function Actions({ onFile }: { onFile: (f: File) => void }) {
  const [menu, setMenu] = useState(false);                     // hover opens it with a mouse, a tap opens it on touch screens
  const [rules, setRules] = useState(false);
  const pick = (label: string, hint: string, accept: string) => (
    <label><b>{label}</b><span>{hint}</span>
      <input type="file" hidden accept={accept} onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) { setMenu(false); onFile(f); } }} /></label>);
  return (<>
    <div className="actions">
      <div className={`upload ${menu ? "open" : ""}`} onMouseLeave={() => setMenu(false)}>
        <button className="action uploadbtn" onClick={() => setMenu(!menu)}>⬆ Upload</button>
        <div className="choices">{pick("Video clip", ".mp4 · .mov · .webm", "video/mp4,video/quicktime,video/webm")}{pick("Text frames", ".txt", ".txt")}</div>
      </div>
      <button className="action rulesbtn" aria-expanded={rules} onClick={() => setRules(!rules)}>＋ Add rules</button>
    </div>
    {rules && <AddRules />}
  </>);
}

export default function Detection() {
  const { run, upload } = useRun();
  return (
    <div className="column">
      <p className="guide">Upload a video clip or text frames and add your rules to see what Hollow detects.<br />Then ask Hollow anything about what it saw.</p>
      <Chat />
      <h2>Test detection</h2>
      <Actions onFile={upload} />
      <Summary run={run} />
      <Video run={run} />
      <Alerts run={run} />
    </div>);
}
