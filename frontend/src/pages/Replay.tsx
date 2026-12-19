import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Alerts, Summary, Video } from "../components/Results";
import { api } from "../lib/api";
import { useRun } from "../lib/useRun";

const FIRST = "driveway_car_night";

/** Opening the tab starts playing: the chosen patrol, else the last upload, else a recorded clip. */
export default function Replay() {
  const { run, replay, stop } = useRun();
  const [params] = useSearchParams();
  const [videos, setVideos] = useState<any[]>([]);
  const [vid, setVid] = useState("");
  useEffect(() => {
    let gone = false;
    api.videos().then((v) => {
      if (gone) return;
      setVideos(v);
      const wanted = [params.get("v"), localStorage.getItem("he-last"), FIRST].find((id) => id && v.some((x) => x.video_id === id)) ?? v[0]?.video_id;
      if (wanted) { setVid(wanted); replay(wanted); }
    });
    return () => { gone = true; };
  }, []);
  return (
    <div className="column">
      <div className="controls">
        <select value={vid} onChange={(e) => { setVid(e.target.value); replay(e.target.value); }}>{videos.map((v) => <option key={v.video_id} value={v.video_id}>{v.title || v.video_id}</option>)}</select>
        {run.running ? <button onClick={stop}>■ Stop</button> : <button disabled={!vid} onClick={() => replay(vid)}>▶ Start</button>}
      </div>
      <Video run={run} />
      <Summary run={run} />
      <Alerts run={run} />
    </div>);
}
