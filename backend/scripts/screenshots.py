import asyncio, sys
from playwright.async_api import async_playwright

import os
OUT = os.path.join(os.path.dirname(__file__), "..", "..", "docs", "screenshots")
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        pg = await b.new_page(viewport={"width": 1440, "height": 900})
        await pg.add_init_script("document.addEventListener('DOMContentLoaded',()=>{const st=document.createElement('style');st.textContent='.side{position:static!important;height:auto!important}';document.head.appendChild(st)})")
        base = "http://127.0.0.1:8000"
        await pg.goto(base); await pg.wait_for_selector("text=How this meets the brief"); await pg.wait_for_timeout(900)
        await pg.screenshot(path=f"{OUT}/01-overview.png", full_page=True)
        # live replay
        await pg.goto(base + "/live"); await pg.wait_for_selector("select")
        await pg.select_option("select >> nth=0", "night_loiter"); await pg.select_option("select >> nth=1", "8")
        await pg.click("text=Start replay"); await pg.wait_for_selector("text=Person loitering at main gate", timeout=30000); await pg.wait_for_timeout(1500)
        await pg.screenshot(path=f"{OUT}/02-live-replay.png", full_page=True)
        # live replay on the video-frame clip
        await pg.select_option("select >> nth=0", "synthetic_patrol"); await pg.select_option("select >> nth=1", "2")
        await pg.click("text=Start replay"); await pg.wait_for_timeout(4200)
        await pg.screenshot(path=f"{OUT}/03-live-video-frames.png", full_page=True)
        # streaming vs sequential ingest of the sample clip (800 ms simulated VLM latency)
        await pg.goto(base + "/live"); await pg.wait_for_selector("text=Sample clip · streaming")
        await pg.click("text=Sample clip · sequential"); await pg.wait_for_selector("text=Total", timeout=60000); await pg.wait_for_timeout(600)
        await pg.click("text=Sample clip · streaming"); await pg.wait_for_selector("text=Ingest runs", timeout=60000)
        await pg.wait_for_function("document.querySelectorAll('.card table tbody tr').length >= 2", timeout=60000); await pg.wait_for_timeout(1200)
        await pg.screenshot(path=f"{OUT}/08-streaming-ingest.png", full_page=True)
        # alerts
        await pg.goto(base + "/logs"); await pg.wait_for_selector("text=Blue Ford F150 spotted at garage, 12:00."); await pg.wait_for_timeout(500)
        await pg.screenshot(path=f"{OUT}/04a-logs.png", full_page=True)
        await pg.goto(base + "/alerts"); await pg.wait_for_selector("text=Person loitering at main gate, 00:04.")
        await pg.click("text=Person loitering at main gate, 00:04."); await pg.wait_for_timeout(700)
        await pg.screenshot(path=f"{OUT}/04-alerts.png", full_page=True)
        # search
        await pg.goto(base + "/search"); await pg.wait_for_selector("text=All truck events"); await pg.click("text=All truck events"); await pg.wait_for_timeout(900)
        await pg.screenshot(path=f"{OUT}/05-search-truck-events.png", full_page=True)
        # rules
        await pg.goto(base + "/rules"); await pg.wait_for_selector("text=Compile"); await pg.click("button:has-text('Compile')"); await pg.wait_for_selector("text=Interpretation")
        await pg.click("button:has-text('Backtest')"); await pg.wait_for_selector("text=Backtest:"); await pg.wait_for_timeout(600)
        await pg.screenshot(path=f"{OUT}/06-rules-backtest.png", full_page=True)
        # chat
        await pg.goto(base + "/chat"); await pg.wait_for_selector("text=Show all truck events")
        for q in ["Show all truck events", "Why was the 00:04 alert raised?", "How many times did the blue F150 come in today?"]:
            await pg.click(f"text={q}"); await pg.wait_for_timeout(900)
        await pg.screenshot(path=f"{OUT}/07-chat.png", full_page=True)
        await b.close()
asyncio.run(main())
