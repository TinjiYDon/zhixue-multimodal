from pathlib import Path
from playwright.sync_api import sync_playwright

out = Path(r"c:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\docs\video-realtime\screens")
out.mkdir(parents=True, exist_ok=True)
cid = "fdc231b7-379e-47b5-bd59-232b7c3c1782"
edge = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=edge, headless=True)
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    page.goto("http://127.0.0.1:5173/", wait_until="networkidle", timeout=60000)
    page.screenshot(path=str(out / "01-home.png"), full_page=True)
    page.goto(f"http://127.0.0.1:5173/course/{cid}", wait_until="networkidle", timeout=60000)
    page.wait_for_timeout(2000)
    page.screenshot(path=str(out / "02-course-timeline.png"), full_page=True)
    # ask
    q = page.locator("textarea, input[type=text]").first
    if q.count():
        q.fill("一开始讲了什么")
        btn = page.get_by_role("button", name="提问")
        if btn.count() == 0:
            btn = page.get_by_text("提问")
        if btn.count():
            btn.first.click()
            page.wait_for_timeout(2500)
    page.screenshot(path=str(out / "03-course-ask.png"), full_page=True)
    browser.close()
print("SHOTS", list(out.glob("*.png")))
