"""Screen-records the walkthrough in a browser, timed to per-segment narration audio, then muxes video + audio.

usage:  python scripts/record_video.py --audio <dir with seg01.* … seg12.*> --base http://127.0.0.1:8000 --out walkthrough.mp4
Segment durations come from the audio files; every segment's actions are spread across that duration.
"""
from __future__ import annotations
import argparse, asyncio, glob, os, subprocess, sys, tempfile, time
from pathlib import Path

import imageio_ffmpeg
from mutagen import File as MFile
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
FF = imageio_ffmpeg.get_ffmpeg_exe()
W, H = 1440, 810
CURSOR_JS = """
const d=document.createElement('div');d.id='__cur';d.style.cssText='position:fixed;z-index:99999;width:18px;height:18px;border-radius:50%;background:rgba(210,105,30,.85);border:2px solid #fff;pointer-events:none;left:-30px;top:-30px;transition:transform .08s;box-shadow:0 0 0 6px rgba(210,105,30,.25)';
document.addEventListener('DOMContentLoaded',()=>document.body.appendChild(d));
document.addEventListener('mousemove',e=>{d.style.left=(e.clientX-9)+'px';d.style.top=(e.clientY-9)+'px'},true);
"""


def audio_for(dirpath: str, n: int) -> str:
    hits = sorted(glob.glob(os.path.join(dirpath, f"seg{n:02d}.*")))
    if not hits:
        raise SystemExit(f"missing audio for segment {n}: expected {dirpath}/seg{n:02d}.(wav|mp3|m4a)")
    return hits[0]


def duration(path: str) -> float:
    m = MFile(path)
    if m is None or not getattr(m, "info", None):
        raise SystemExit(f"cannot read duration of {path}")
    return float(m.info.length)


class Rec:
    def __init__(self, page, base):
        self.p, self.base = page, base
        self.x, self.y = 700, 400

    async def goto(self, path, wait=None):
        await self.p.goto(self.base + path if path.startswith("/") else path)
        if wait:
            await self.p.wait_for_selector(wait, timeout=60000)

    async def move(self, sel=None, text=None, nth=0):
        loc = self.p.get_by_text(text, exact=False).nth(nth) if text else self.p.locator(sel).nth(nth)
        await loc.scroll_into_view_if_needed()
        bb = await loc.bounding_box()
        if not bb:
            return None
        tx, ty = bb["x"] + min(bb["width"] / 2, 140), bb["y"] + bb["height"] / 2
        await self.p.mouse.move(tx, ty, steps=22)
        self.x, self.y = tx, ty
        return loc

    async def click(self, sel=None, text=None, nth=0):
        loc = await self.move(sel, text, nth)
        if loc:
            await asyncio.sleep(0.25)
            await loc.click()

    async def scroll(self, dy, steps=18):
        for _ in range(steps):
            await self.p.mouse.wheel(0, dy / steps)
            await asyncio.sleep(0.03)


async def run_steps(steps, dur):
    """steps: [(fraction_of_segment, coroutine_factory)] — each starts no earlier than its fraction of `dur`."""
    t0 = time.monotonic()
    for frac, fn in steps:
        await asyncio.sleep(max(0, frac * dur - (time.monotonic() - t0)))
        await fn()
    await asyncio.sleep(max(0, dur - (time.monotonic() - t0)))


def terminal_html(lines: list[str]) -> str:
    body = "\n".join(lines).replace("&", "&amp;").replace("<", "&lt;")
    return f"""<html><body style="margin:0;background:#0b1f3a;color:#d8dfec;font:15px/1.5 Consolas,monospace;padding:30px">
<div style="color:#aab6cc;margin-bottom:10px">$ cd backend &amp;&amp; python -m pytest tests -v</div><pre id=o style="white-space:pre-wrap;margin:0">{body}</pre></body></html>"""


def process_html() -> str:
    log = (ROOT / "PROCESS_LOG.md").read_text(encoding="utf-8").replace("&", "&amp;").replace("<", "&lt;")
    return f"""<html><body style="margin:0;background:#f6f1e4;color:#0b1f3a;font:15px/1.55 'Segoe UI',sans-serif;padding:34px 60px">
<pre style="white-space:pre-wrap;font:14px/1.55 Consolas,monospace">{log}</pre></body></html>"""


async def main(a):
    n_seg = 12
    files = [audio_for(a.audio, i + 1) for i in range(n_seg)]
    durs = [duration(f) for f in files]
    print("segment durations:", [round(d, 1) for d in durs], "total", round(sum(durs) + 0.6 * n_seg, 1), "s")
    pytest_out = subprocess.run([sys.executable, "-m", "pytest", "tests", "-v", "--no-header", "-p", "no:cacheprovider"], cwd=ROOT / "backend", capture_output=True, text=True).stdout.splitlines()
    tmp = tempfile.mkdtemp()
    starts: list[float] = []
    async with async_playwright() as p:
        b = await p.chromium.launch()
        ctx = await b.new_context(viewport={"width": W, "height": H}, record_video_dir=tmp, record_video_size={"width": W, "height": H})
        await ctx.add_init_script(CURSOR_JS)
        page = await ctx.new_page()
        r = Rec(page, a.base)
        t_begin = time.monotonic()
        await r.goto("/", "text=How this meets the brief")          # warm-up (also wakes a sleeping server) — cut from the final video
        warm = time.monotonic() - t_begin
        await asyncio.sleep(1)
        t_zero = time.monotonic()                                    # video offset of segment 1 start
        offset0 = t_zero - t_begin

        def mark():
            starts.append(time.monotonic() - t_begin)

        async def seg(i, steps):
            mark()
            await run_steps(steps, durs[i] + 0.6)

        # 1 hook + spec
        await seg(0, [(0.0, lambda: r.goto("/", "text=How this meets the brief")), (0.30, lambda: r.scroll(380)), (0.6, lambda: r.move(text="Alerts from rules")), (0.85, lambda: r.scroll(-380))])
        # 2 architecture
        await seg(1, [(0.0, lambda: r.goto("file:///" + str(ROOT / "docs/report/report.html").replace("\\", "/"))), (0.12, lambda: r.scroll(520, 30)), (0.55, lambda: r.move(text="One code path"))])
        # 3 logs
        async def vehicle_filter():
            await p_select("select >> nth=1", "vehicle")
        async def p_select(sel, val):
            await r.move(sel); await page.select_option(sel, val)
        await seg(2, [(0.0, lambda: r.goto("/logs", "text=log lines")), (0.25, vehicle_filter), (0.55, lambda: r.click(text="Blue Ford F150 spotted at garage, 12:00.")), (0.85, lambda: r.move(text="frame #"))])
        # 4 live night patrol
        async def pick(v):
            await r.move("select >> nth=0"); await page.select_option("select >> nth=0", v); await page.select_option("select >> nth=1", "1")
        await seg(3, [(0.0, lambda: r.goto("/live", "select")), (0.06, lambda: pick("night_loiter")), (0.16, lambda: r.click(text="Start replay")), (0.85, lambda: r.move(".timeline"))])
        # 5 alerts
        await seg(4, [(0.0, lambda: r.goto("/alerts", "text=11 alerts")), (0.12, lambda: r.click(text="Person loitering at main gate, 00:04.")), (0.45, lambda: r.scroll(300)), (0.62, lambda: r.move(text="×5")), (0.82, lambda: r.move(text="entered 4 times today"))])
        # 6 emergency
        await seg(5, [(0.0, lambda: r.goto("/live", "select")), (0.05, lambda: pick("perimeter_breach")), (0.15, lambda: r.click(text="Start replay")), (0.7, lambda: r.move(".toast"))])
        # 7 indexed frames
        async def semantic():
            await r.click("input[placeholder^='Semantic']"); await page.keyboard.type("white van backyard", delay=55); await page.keyboard.press("Enter")
        await seg(6, [(0.0, lambda: r.goto("/search", "text=All truck events")), (0.1, lambda: r.click(text="All truck events")), (0.35, lambda: r.click(text="After midnight")), (0.6, semantic)])
        # 8 agent
        await seg(7, [(0.0, lambda: r.goto("/chat", "text=Show all truck events")), (0.1, lambda: r.click(text="What objects were in the video?")), (0.38, lambda: r.click(text="Show all truck events")), (0.62, lambda: r.click(text="Why was the 00:04 alert raised?")), (0.85, lambda: r.scroll(400))])
        # 9 rules
        await seg(8, [(0.0, lambda: r.goto("/rules", "text=Compile")), (0.15, lambda: r.click("button:has-text('Compile')")), (0.45, lambda: r.click("button:has-text('Backtest')")), (0.8, lambda: r.move("button:has-text('Activate')"))])
        # 10 scale + video path
        async def hood():
            await page.locator("details.hood summary").click(); await r.scroll(500)
        async def clip():
            await pick("synthetic_patrol"); await page.select_option("select >> nth=1", "2")
        await seg(9, [(0.0, lambda: r.goto("/", "text=Under the hood")), (0.08, hood), (0.45, lambda: r.goto("/live", "select")), (0.52, clip), (0.6, lambda: r.click(text="Start replay"))])
        # 11 process
        await page.goto("about:blank")
        mark()
        t = time.monotonic()
        await page.set_content(process_html()); await asyncio.sleep(durs[10] * 0.42)
        await page.set_content(terminal_html([]))
        shown, total = [], pytest_out
        steps_left = durs[10] * 0.5
        n = max(1, len(total) // 14)
        for i in range(0, len(total), n):
            await page.evaluate("t=>document.getElementById('o').textContent=t", "\n".join(total[: i + n]))
            await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await asyncio.sleep(steps_left / (len(total) / n + 1))
        await asyncio.sleep(max(0, durs[10] + 0.6 - (time.monotonic() - t)))
        # 12 limits + next steps
        await seg(11, [(0.0, lambda: r.goto("file:///" + str(ROOT / "docs/report/report.html").replace("\\", "/"))), (0.05, lambda: r.move(text="Known gaps.")), (0.5, lambda: r.move(text="Next steps"))])
        await asyncio.sleep(1.2)
        vpath = await page.video.path()
        await ctx.close(); await b.close()

    # --- mux: drop warm-up, lay each narration at its segment start
    out = os.path.abspath(a.out)
    cut = starts[0]
    inputs, filt = [], []
    for i, f in enumerate(files):
        inputs += ["-i", f]
        filt.append(f"[{i + 1}:a]adelay={int((starts[i] - cut) * 1000)}|{int((starts[i] - cut) * 1000)}[a{i}]")
    mix = "".join(f"[a{i}]" for i in range(len(files))) + f"amix=inputs={len(files)}:normalize=0[aout]"
    cmd = [FF, "-y", "-ss", f"{cut:.2f}", "-i", str(vpath), *inputs, "-filter_complex", ";".join(filt) + ";" + mix,
           "-map", "0:v", "-map", "[aout]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast", "-crf", "22", "-c:a", "aac", "-b:a", "160k", "-shortest", out]
    subprocess.run(cmd, check=True)
    print("wrote", out, "| narration segment starts (s):", [round(s - cut, 1) for s in starts])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", required=True); ap.add_argument("--base", default="http://127.0.0.1:8000"); ap.add_argument("--out", default="walkthrough.mp4")
    asyncio.run(main(ap.parse_args()))
