"""Screenshots for the README:  python scripts/screenshots.py [BASE_URL]   (default http://127.0.0.1:8000)
Needs `pip install playwright && playwright install chromium`."""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "docs" / "screenshots"
BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000").rstrip("/")
SLOW = 240_000


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_page(viewport={"width": 1280, "height": 850})
        shot = lambda name, full=False: pg.screenshot(path=str(OUT / f"{name}.png"), full_page=full)
        nav = lambda tab: pg.click(f".nav >> text={tab}")
        pg.goto(BASE, timeout=SLOW); pg.wait_for_timeout(1300); shot("00-splash")
        pg.wait_for_selector("text=Test detection", timeout=SLOW); pg.wait_for_timeout(1500)
        pg.fill(".ask input", "Was there an attempted abduction? When?"); pg.keyboard.press("Enter")
        pg.wait_for_selector(".msg.bot:not(.muted)", timeout=SLOW); pg.wait_for_timeout(1000); shot("01-detection")
        pg.hover(".uploadbtn"); pg.wait_for_timeout(300); shot("02-upload")
        with pg.expect_file_chooser() as chooser:
            pg.click(".choices label:nth-child(2)")
        chooser.value.set_files(str(REPO / "inputs" / "text_frames" / "child_abduction_attempt.txt"))
        pg.wait_for_selector("text=Possible abduction >> nth=0", timeout=SLOW); pg.wait_for_timeout(15000)
        pg.mouse.move(0, 0); shot("03-results", True)
        nav("Replay"); pg.wait_for_timeout(1000)
        pg.select_option(".controls select", "gate_loiter_day"); pg.wait_for_timeout(11000); shot("04-replay")
        nav("Search"); pg.wait_for_timeout(5000); shot("05-search")
        nav("Logs"); pg.wait_for_timeout(2500); shot("06-logs")
        pg.click("button.theme"); nav("Detection"); pg.wait_for_timeout(1500); shot("07-dark")
        browser.close()


if __name__ == "__main__":
    main()
