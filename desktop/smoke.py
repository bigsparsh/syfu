"""Test an installed desktop copy with a disposable browser and workspace."""
import os
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
PYTHON = "runtime/python.exe" if os.name == "nt" else "runtime/bin/python3.14"


@contextmanager
def service(app, home, port=0):
    command = [app/PYTHON, "-B", "-I", app/"launch.py", "--headless",
               "--home", home, "--port", str(port)]
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True, cwd=app) as proc:
        try:
            url = proc.stdout.readline().strip()
            assert url.startswith("http://127.0.0.1:"), "Desktop did not start"
            yield url
            assert proc.wait(timeout=30) == 0
        finally:
            if proc.poll() is None:
                proc.terminate()


def smoke(app, temp):
    home = temp / "user data"
    backup = temp / "test.zip"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=os.getenv("BROWSER_CHANNEL", "chrome"))
        page = browser.new_page()
        page.set_default_timeout(30000)
        expect.set_options(timeout=20000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        with service(app, home) as url:
            port = urlsplit(url).port
            origin = f"http://127.0.0.1:{port}"
            assert page.request.get(origin + "/api/tasks").status == 403
            page.goto(url)
            page.get_by_role("button", name="Open settings").click()
            page.get_by_label("Start", exact=True).fill("07:45")
            page.get_by_role("link", name="Videos & interests").click()
            expect(page.get_by_label("Start", exact=True)).to_be_hidden()
            page.get_by_role("link", name="General", exact=True).click()
            expect(page.get_by_label("Start", exact=True)).to_have_value("07:45")
            page.set_viewport_size({"width":390, "height":844})
            page.get_by_role("button", name="Open menu").click()
            page.get_by_role("button", name="Home", exact=True).click()
            expect(page.get_by_text("Open tasks", exact=True)).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            page.get_by_role("button", name="Open menu").click()
            page.get_by_role("button", name="Settings", exact=True).click()
            expect(page.locator("aside[inert]")).to_have_count(1)
            expect(page.get_by_role("navigation", name="Main")).not_to_be_in_viewport()
            page.set_viewport_size({"width":1280, "height":820})
            page.get_by_role("link", name="Backup & recovery").click()
            expect(page.get_by_text("Download backup")).to_be_visible()
            assert page.request.get(origin+"/api/health").ok
            assert page.request.get(origin+"/api/provider").ok
            assert page.request.post(origin+"/api/desktop/quit",headers={"Origin":"https://invalid.test"}).status == 403
            page.get_by_role("link", name="Gemini", exact=True).click()
            page.get_by_label("Model override").fill("test-model")
            page.get_by_text("Save provider").click()
            expect(page.get_by_text("Configuration saved.")).to_be_visible()
            page.route("**/api/google", lambda route: route.fulfill(json=dict(configured=False, accounts=[])))
            page.get_by_role("button",name="Google",exact=True).click()
            expect(page.get_by_text("Connect Google · Desktop setup")).to_be_visible()
            expect(page.get_by_label("Desktop OAuth JSON")).to_be_visible()
            page.set_viewport_size({"width":320, "height":760})
            expect(page.get_by_label("Gmail read")).to_be_visible()
            assert page.locator(".permissions").evaluate("t => t.scrollWidth <= t.parentElement.clientWidth + 1")
            page.set_viewport_size({"width":1280, "height":820})
            page.unroute("**/api/google")
            services=["gmail","calendar","tasks","photos","drive","docs","sheets","slides"]
            flags={s:dict(read=True,write=s!="photos",ai=True,memory=False) for s in services}
            actions=[]
            def google_mock(route):
                path=urlsplit(route.request.url).path
                if path=="/api/google":
                    route.fulfill(json=dict(configured=True,accounts=[
                        dict(id="demo",email="demo@example.com",permissions=flags,auto=False,synced=0,error="")]))
                elif "/items/" in path:
                    route.fulfill(json=[dict(id="m",title="Trial message",text="Example",to="sample@example.com")])
                elif "/content/" in path:
                    route.fulfill(json={"text":"Preview body"})
                elif "/publish/" in path:
                    actions.append(route.request.post_data_json)
                    route.fulfill(json={"id":"sent"})
                else:
                    route.fulfill(json={})
            page.route("**/api/google**",google_mock)
            page.reload()
            expect(page.get_by_text("Trial message",exact=True)).to_be_visible()
            page.get_by_text("Trial message",exact=True).click()
            page.get_by_role("button",name="Draft reply").click()
            page.get_by_label("Content",exact=True).fill("Sample only")
            page.get_by_role("button",name="Review change").click()
            expect(page.get_by_role("button",name="Confirm and send")).to_be_visible()
            assert not actions
            page.get_by_role("button",name="Confirm and send").click()
            expect(page.get_by_text("Google accepted the change.")).to_be_visible()
            assert len(actions)==1 and actions[0]["confirmed"]
            for name in ["Calendar","Google Tasks","Photos","Drive","Docs","Sheets","Slides"]:
                page.get_by_role("button",name=name,exact=True).click()
                expect(page.get_by_text("Trial message",exact=True)).to_be_visible()
            page.unroute("**/api/google**",google_mock)
            page.get_by_role("button", name="Settings",exact=True).click()
            page.get_by_role("link", name="Backup & recovery").click()
            assert page.request.post(origin+"/api/tasks",data={"tasks":[{"title":"Before"}]}).ok
            prefs = dict(enabled=True, interests=["Math"], channels=["3Blue1Brown"])
            assert page.request.put(origin+"/api/discovery", data=prefs).ok
            with page.expect_download() as file:
                page.get_by_text("Download backup").click()
            file.value.save_as(backup)
            with ZipFile(backup) as archive:
                assert "main.db" in archive.namelist() and "model.txt" in archive.namelist()
                assert "google.db" not in archive.namelist()
                assert archive.testzip() is None
            assert page.request.post(origin+"/api/tasks",data={"tasks":[{"title":"After"}]}).ok
            assert page.request.put(origin+"/api/discovery", data=dict(prefs, enabled=False)).ok
            assert page.request.post(origin+"/api/desktop/quit").ok
        subprocess.run([app/PYTHON, "-I", "-B", app/"launch.py", "--home",home,
                        "--port","0","--restore",backup],check=True,cwd=app)
        assert list(temp.glob("user data-before-*"))
        with service(app, home, port) as url:
            page.goto(url)
            expect(page.get_by_role("button", name="Tasks",exact=True)).to_be_visible()
            restored = page.request.get(origin+"/api/discovery").json()
            assert all(restored[k] == v for k, v in prefs.items())
            assert [r["title"] for r in page.request.get(origin+"/api/tasks").json()] == ["Before"]
            assert page.request.get(origin+"/api/provider").json()["model"] == "test-model"
            assert page.request.post(origin+"/api/desktop/quit").ok
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    source = ROOT / ".package/SYFU"
    with tempfile.TemporaryDirectory() as work:
        temp = Path(work).resolve()
        target = temp / "SYFU install"
        if "--staged" in sys.argv:
            target = source
        else:
            subprocess.run([source/PYTHON, "-I", "-B", source/"install.py", "--target",target], check=True)
        smoke(target, temp)
        print("Desktop launch, onboarding, settings, backup, restore and restart passed")
