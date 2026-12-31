from pathlib import Path
from playwright.sync_api import sync_playwright

out = Path(r"c:\Users\lenovo\Desktop\大创 zhixue\zhixue-multimodal\docs\video-realtime\screens")
cid = "fdc231b7-379e-47b5-bd59-232b7c3c1782"
edge = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"

with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=edge, headless=True)
    page = browser.new_page(viewport={"width": 1400, "height": 900})
    page.goto(f"http://127.0.0.1:5173/course/{cid}", wait_until="networkidle", timeout=60000)
    page.wait_for_timeout(1500)
    page.locator("input[placeholder='请输入问题']").fill("一开始讲了什么")
    page.get_by_role("button", name="提问").click()
    page.wait_for_timeout(3000)
    page.screenshot(path=str(out / "03-course-ask.png"), full_page=True)
    # scroll side into view - also crop-ish by viewport shot of answer
    page.locator(".answer").screenshot(path=str(out / "03b-ask-answer.png"))
    browser.close()
print("ask shots ok")
