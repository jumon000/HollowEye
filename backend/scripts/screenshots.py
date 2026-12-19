"""Dashboard screenshots for the README:  python scripts/screenshots.py [BASE_URL]   (default http://127.0.0.1:8000)
Needs `pip install playwright && playwright install chromium` (or CHROME=/path/to/chrome)."""
import asyncio
import os
import sys

from playwright.async_api import async_playwright

OUT = os.path.join(os.path.dirname(__file__), "..", "..", "docs", "screenshots")
BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")


async def main():
    os.makedirs(OUT, exist_ok=True)
    async with async_playwright() as p:
        kw = {"executable_path": os.environ["CHROME"], "args": ["--no-sandbox"]} if os.environ.get("CHROME") else {}
        b = await p.chromium.launch(**kw)
        pg = await b.new_page(viewport={"width": 1440, "height": 900})
        shot = lambda name: pg.screenshot(path=f"{OUT}/{name}.png")
        await pg.goto(BASE, timeout=120000); await pg.wait_for_timeout(1300); await shot("00-splash")
        await pg.wait_for_selector("text=Upload a clip", timeout=180000); await pg.wait_for_timeout(3500); await shot("00-dashboard")
        await pg.click("button.theme"); await pg.wait_for_timeout(500); await shot("00-dashboard-dark"); await pg.click("button.theme")
        await pg.goto(BASE + "/briefing"); await pg.wait_for_selector("text=How this meets the brief", timeout=180000); await pg.wait_for_timeout(1500)
        await shot("01-briefing")
        await pg.goto(BASE + "/replay"); await pg.wait_for_selector("select")
        await pg.select_option("select >> nth=0", "driveway_car_night"); await pg.select_option("select >> nth=1", "1")
        await pg.click("text=Start replay"); await pg.wait_for_timeout(3800); await shot("02-live-replay-boxes")
        await pg.select_option("select >> nth=0", "child_abduction_attempt"); await pg.select_option("select >> nth=1", "8"); await pg.click("text=Start replay")
        await pg.wait_for_selector("text=Possible abduction", timeout=40000); await pg.wait_for_timeout(800); await shot("03-live-text-frames")
        await pg.goto(BASE + "/replay"); await pg.wait_for_selector("select")
        await pg.select_option("select >> nth=0", "gate_loiter_day"); await pg.select_option("select >> nth=1", "8"); await pg.click("text=Start replay")
        await pg.wait_for_timeout(9000); await pg.screenshot(path=f"{OUT}/09-tracks-gate-loiter.png", full_page=True)
        await pg.goto(BASE + "/search"); await pg.wait_for_timeout(800)
        await pg.select_option("select >> nth=3", "shop_street_rain"); await pg.wait_for_timeout(2000); await shot("04-indexed-frames-boxes")
        await pg.goto(BASE + "/alerts"); await pg.wait_for_timeout(1500); await shot("05-alerts")
        await pg.goto(BASE + "/logs"); await pg.wait_for_timeout(1200); await shot("06-logs")
        await pg.goto(BASE + "/chat"); await pg.wait_for_selector("input")
        await pg.fill("input", "Was there an attempted abduction? When?"); await pg.keyboard.press("Enter")
        await pg.wait_for_selector("text=18:15", timeout=150000); await pg.wait_for_timeout(1500); await shot("07-chat")
        await pg.goto(BASE + "/rules"); await pg.wait_for_timeout(1200); await shot("08-rules-upload")
        await b.close()

asyncio.run(main())
