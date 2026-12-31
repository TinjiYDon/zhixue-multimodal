# -*- coding: utf-8 -*-
from pathlib import Path

from playwright.sync_api import sync_playwright

out = Path(r"c:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\docs\video-realtime\screens")
cid = (out.parent / "seeded_course_id.txt").read_text(encoding="utf-8").strip()
edge = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=edge, headless=True)
    page = browser.new_page(viewport={"width": 1440, "height": 920})
    page.goto("http://127.0.0.1:5173/", wait_until="networkidle", timeout=60000)
    page.screenshot(path=str(out / "01-home.png"), full_page=True)
    page.goto(f"http://127.0.0.1:5173/course/{cid}", wait_until="networkidle", timeout=60000)
    page.wait_for_timeout(2500)
    try:
        page.get_by_text("第2页", exact=False).first.click(timeout=3000)
        page.wait_for_timeout(1000)
    except Exception:
        pass
    page.screenshot(path=str(out / "02-course-timeline.png"), full_page=True)
    page.locator("input[placeholder='请输入问题']").fill("这个片段主要在讲什么")
    page.get_by_role("button", name="提问").click()
    page.wait_for_timeout(3000)
    page.screenshot(path=str(out / "03-course-ask.png"), full_page=True)
    browser.close()
print("screens done", cid)
