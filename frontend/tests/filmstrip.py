"""Run with backend Python after building frontend. All browser requests are isolated."""
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import threading
from types import SimpleNamespace
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright, expect
from syfu.screen_timeline import Filters, timeline, filmstrip


def run():
    dist = Path(__file__).resolve().parents[1] / "dist"
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE captures(id,utc,offset_minutes,display,app,state,slot,digest);
        CREATE TABLE capture_info(capture,role,idle);
        CREATE TABLE frame_marks(capture,starred,note);
        CREATE TABLE frame_text(capture,body);
        CREATE TABLE text_queue(capture,failed);
        CREATE TABLE observations(capture,confidence,source,reason);
        CREATE TABLE processing(capture,state);
        CREATE TABLE sessions(id,summary);
        CREATE TABLE ticks(slot,display,result);
    """)
    archive=SimpleNamespace(lock=threading.Lock(),db=db)
    base=int(datetime(2026,1,2,12,tzinfo=timezone.utc).timestamp())
    for i in range(32):
        t=base+300*i
        for d in (1,5):
            if i==30 and d==5:
                db.execute("INSERT INTO ticks VALUES(?,?,?)",(t,"DISPLAY5","Skipped"))
                continue
            key=f"{i*10+d:032x}"
            db.execute("INSERT INTO captures VALUES(?,?,?,?,?,?,?,?)",
                       (key,t*1000+d*20,0,f"DISPLAY{d}","app","stored",
                        str(t) if i<31 else "manual-batch-sample",key))
            db.execute("INSERT INTO sessions VALUES(?,?)",(key,f"Topic {i}" + (" long observation"*18 if d==1 else "")))
    result=filmstrip(archive)
    assert len(result["items"])==32
    assert len(result["items"][-1]["frames"])==2
    assert result["items"][-2]["frames"]["DISPLAY5"]["missing"]
    assert filmstrip(archive,datetime(2026,1,1).date())["items"]==[]
    print("Paired frames, manual batch, gap and empty day passed",flush=True)

    def serve(route):
        path=urlsplit(route.request.url).path
        if path=="/":
            return route.fulfill(content_type="text/html",body=(dist/"index.html").read_text().replace("<html ", "<html data-desktop "))
        if path.startswith("/assets/"):
            return route.fulfill(path=dist/path[1:])
        if path=="/api/desktop":
            return route.fulfill(json={"screenControls":True,"restore":None,"workspace":"fixture"})
        if path.endswith("/filmstrip"):
            return route.fulfill(json=result)
        if "/image/" in path:
            return route.fulfill(content_type="image/svg+xml",body='<svg xmlns="http://www.w3.org/2000/svg" width="960" height="540"><rect width="960" height="540" fill="#456"/></svg>')
        if "/timeline/" in path and not path.endswith(("/open","/close")):
            return route.fulfill(json=timeline(archive,Filters(**route.request.post_data_json)))
        return route.fulfill(json={})

    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="msedge",headless=True)
        page=browser.new_page(viewport={"width":1440,"height":900})
        page.add_init_script("localStorage.setItem(\u0027syfu.welcome\u0027,\u00271\u0027)")
        page.route("**/*",serve)
        page.set_default_timeout(5000)
        page.goto("http://localhost:8765/#/dashboard/timeline")
        expect(page.locator(".preview img")).to_have_count(2)
        page.get_by_label("Previous moment").click()
        expect(page.locator(".preview img")).to_have_count(1)
        page.get_by_label("Next moment").click()
        page.locator(".preview").first.click()
        expect(page.locator("dialog.large")).to_be_visible()
        page.keyboard.press("Escape")
        page.get_by_role("button",name="Search screenshots").click()
        expect(page.locator(".shot")).to_have_count(24)
        for w in (1600, 390, 1440):
            page.set_viewport_size({"width":w,"height":900})
            sizes=page.locator(".shot").evaluate_all("cards=>cards.map(c=>[c.offsetWidth,c.offsetHeight])")
            assert max(h for _,h in sizes)-min(h for _,h in sizes)<=1, sizes
            assert max(x for x,_ in sizes)-min(x for x,_ in sizes)<=1, sizes
        page.get_by_placeholder("Summary, app, date or evidence ID").fill("Topic 17")
        expect(page.locator(".shot")).to_have_count(2)
        page.get_by_text("Show on timeline",exact=False).first.click()
        expect(page.locator(".controls time")).to_have_text("13:25:00")
        page.locator(".track").focus()
        page.keyboard.press("ArrowRight")
        expect(page.locator(".controls time")).to_have_text("13:30:00")
        clip = page.locator(".lane").first.locator(".clip").nth(18).bounding_box()
        assert clip
        page.mouse.move(clip["x"]+10,clip["y"]+15)
        page.mouse.down()
        page.mouse.move(clip["x"]+105,clip["y"]+15,steps=4)
        page.mouse.up()
        expect(page.locator(".controls time")).to_have_text("13:35:00")
        page.get_by_role("button",name="Play",exact=True).click()
        expect(page.locator(".controls time")).to_have_text("13:40:00")
        page.get_by_role("button",name="Pause",exact=True).click()
        page.get_by_label("Zoom timeline in").click()
        expect(page.locator(".controls time")).to_have_text("13:40:00")
        for width in (1440,390):
            page.set_viewport_size({"width":width,"height":900})
            assert page.locator(".workspace-content").evaluate("el=>el.scrollWidth<=el.clientWidth+1")
        browser.close()
        print("Gallery jump, scrub, playback, zoom, navigation, full size and responsive layout passed")


if __name__=="__main__":
    run()
