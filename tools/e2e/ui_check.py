"""Browser check of the React web app (Playwright driving the installed Microsoft Edge, headless).

Logs in, visits every route at desktop and phone width, performs a census entry and an expert review through
the UI, saves screenshots to reports/phase5/ui/ and exits non-zero on any JavaScript error, failed request,
horizontal overflow or failed interaction.

Usage: C:/AgriNexaData/venv/Scripts/python.exe -I tools/e2e/ui_check.py --base http://127.0.0.1:8600 --password-file C:/AgriNexaData/e2e_pw.txt
"""
import argparse, json, os, sys, time
from playwright.sync_api import sync_playwright

ROUTES = ["/", "/pollination", "/learning", "/map", "/pollination/capture", "/pollination/observations", "/pollination/census",
          "/pollination/review", "/pollination/conditions", "/pollination/report", "/settings/estates", "/settings/users", "/settings/models", "/modules", "/simulator"]


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--base", required=True); ap.add_argument("--password-file", required=True)
    ap.add_argument("--out", default="reports/phase5/ui"); a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    for f in os.listdir(a.out):
        if f.endswith(".png"):
            os.remove(os.path.join(a.out, f))
    pw = open(a.password_file).read().strip()
    errors, results = [], []
    overflow = "document.documentElement.scrollWidth > window.innerWidth + 1"
    with sync_playwright() as p:
        br = p.chromium.launch(channel="msedge", headless=True)
        for label, vp in (("desktop", {"width": 1440, "height": 900}), ("phone", {"width": 390, "height": 844})):
            ctx = br.new_context(viewport=vp); pg = ctx.new_page()
            pg.on("console", lambda m, l=label: m.type == "error" and errors.append(f"{l} console: {m.text}"))
            pg.on("pageerror", lambda e, l=label: errors.append(f"{l} js: {e}"))
            pg.on("response", lambda r, l=label: r.status >= 500 and errors.append(f"{l} http {r.status} {r.url}"))
            pg.goto(a.base + "/login"); pg.wait_for_load_state("networkidle")
            pg.screenshot(path=f"{a.out}/{label}_login.png")
            pg.fill("input[name=u]", "e2e_admin"); pg.fill("input[name=p]", pw); pg.click("button.primary")
            pg.wait_for_selector(".topnav", timeout=15000)
            for r in ROUTES:
                pg.goto(a.base + r); pg.wait_for_load_state("networkidle"); time.sleep(0.8)
                name = r.strip("/").replace("/", "_") or "overview"
                pg.screenshot(path=f"{a.out}/{label}_{name}.png", full_page=True)
                results.append({"viewport": label, "page": r, "horizontal_overflow": pg.evaluate(overflow)})
            # estate map: select a block that has data -> side panel shows it
            pg.goto(a.base + "/map"); pg.wait_for_load_state("networkidle"); time.sleep(0.6)
            tiles = pg.locator("button.tile:not(.nodata)")
            if tiles.count():
                code = tiles.first.locator(".code").inner_text()
                tiles.first.click(); time.sleep(0.8)
                ok = pg.locator(".panel h2", has_text=code).count() > 0
                for lay in ("Captures", "Fruit set", "Weevils / spikelet"):
                    pg.locator(".map-toolbar .seg button", has_text=lay).first.click(); time.sleep(0.2)
                pg.screenshot(path=f"{a.out}/{label}_map_selected.png", full_page=True)
                results.append({"viewport": label, "page": "map select", "panel_shows_block": ok,
                                "nodata_tiles": pg.locator("button.tile.nodata").count(), "horizontal_overflow": pg.evaluate(overflow)})
            # observation detail (first row)
            pg.goto(a.base + "/pollination/observations"); pg.wait_for_load_state("networkidle")
            if pg.locator("tr.click").count():
                pg.locator("tr.click").first.click(); pg.wait_for_load_state("networkidle")
                try:
                    pg.wait_for_selector("text=total rain", timeout=30000); wx = True
                except Exception:
                    wx = False
                time.sleep(0.8)
                pg.screenshot(path=f"{a.out}/{label}_observation_detail.png", full_page=True)
                results.append({"viewport": label, "page": "observation detail", "weather_loaded": wx, "horizontal_overflow": pg.evaluate(overflow)})
            if label == "desktop":
                # census flow through the UI
                pg.goto(a.base + "/pollination/census"); pg.wait_for_load_state("networkidle")
                pg.click("text=Tag inflorescence"); pg.fill(".modal input[placeholder='R12-P07']", "UI-P2")
                pg.fill(".modal input[placeholder='F-001']", f"UI-F{int(time.time()) % 100000}")
                pg.click(".modal button.primary"); pg.wait_for_url("**/pollination/census/*", timeout=10000); pg.wait_for_load_state("networkidle")
                pg.click("text=Record bunch analysis")
                nums = pg.locator(".modal input[type=number]")
                nums.nth(1).fill("900"); nums.nth(2).fill("100"); nums.nth(3).fill("0")
                pg.click(".modal button.primary"); time.sleep(1.2); pg.wait_for_load_state("networkidle")
                ok = pg.locator(".ring", has_text="90.0%").count() > 0
                results.append({"viewport": label, "page": "census flow", "fruit_set_ring_90pct": ok})
                pg.screenshot(path=f"{a.out}/{label}_tag_detail.png", full_page=True)
                # expert review with keyboard shortcut
                pg.goto(a.base + "/pollination/review"); pg.wait_for_load_state("networkidle"); time.sleep(0.8)
                if pg.locator(".review").count():
                    before = pg.locator(".card", has_text="reviewed this session").inner_text()
                    pg.keyboard.press("3"); pg.keyboard.press("Enter"); time.sleep(1.2)
                    after = pg.locator(".card", has_text="reviewed this session").inner_text()
                    results.append({"viewport": label, "page": "review flow", "keyboard_review_saved": "1 reviewed" in after and before != after})
            ctx.close()
        br.close()
    bad = [r for r in results if r.get("horizontal_overflow") or False in (r.get("weather_loaded"), r.get("fruit_set_ring_90pct"),
                                                                           r.get("keyboard_review_saved"), r.get("panel_shows_block"))]
    out = {"results": results, "errors": errors, "problems": bad}
    json.dump(out, open(f"{a.out}/ui_check.json", "w", encoding="utf-8"), indent=2)
    print(f"checks {len(results)}  errors {len(errors)}  problems {len(bad)}")
    for e in errors[:10]:
        print("ERR", e)
    for b in bad:
        print("BAD", b)
    sys.exit(1 if errors or bad else 0)


if __name__ == "__main__":
    main()
