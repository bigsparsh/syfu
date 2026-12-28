"""Build frontend first, then run with backend Python and Playwright Chrome."""
import os
import socket
import tempfile
import threading
import time
from pathlib import Path

import platformdirs
import uvicorn
from fastapi.staticfiles import StaticFiles
from playwright.sync_api import sync_playwright, expect
from sqlalchemy import create_engine, event

import syfu.core.db as db


def workflows(page, base):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(20000)
    expect.set_options(timeout=15000)
    page.goto(base + "/#/dashboard/projects")
    dialog = page.get_by_role("dialog")

    def click(label):
        page.get_by_role("button", name=label, exact=True).click()

    def fill(label, text):
        dialog.get_by_label(label, exact=True).fill(text)

    def save():
        click("Save")
        expect(dialog).to_have_count(0)

    def delete(label):
        click("Delete " + label)
        click("Confirm delete")
        expect(dialog).to_have_count(0)

    def points():
        if not page.locator("details[open]").count():
            page.locator("summary").first.click()
        click("Add point")
        fill("Point title", "Milestone")
        fill("Description", "Initial")
        save()
        if not page.locator("details[open]").count():
            page.locator("summary").first.click()
        click("Edit point")
        fill("Point title", "Revision")
        save()
        if not page.locator("details[open]").count():
            page.locator("summary").first.click()
        expect(page.get_by_text("Revision", exact=True)).to_be_visible()
        delete("point")
        expect(page.locator("summary").first).to_contain_text("(0)")

    click("New project")
    fill("Title", "Alpha")
    save()
    click("Edit project")
    fill("Title", "Beta")
    save()
    expect(page.get_by_role("heading", name="Beta")).to_be_visible()
    points()
    click("Agendas")
    click("New agenda")
    fill("Title", "Publish")
    fill("Description", "Release")
    dialog.get_by_label("Project").select_option(label="Beta")
    save()
    click("Edit agenda")
    dialog.get_by_label("Period").select_option("monthly")
    save()
    expect(page.get_by_text("monthly Beta")).to_be_visible()
    points()
    click("Tasks")
    click("New")
    page.locator("form input[required]").fill("Write docs")
    page.get_by_label("Project", exact=True).select_option(label="Beta")
    click("Create")
    expect(page.get_by_text("Write docs", exact=True)).to_be_visible()
    points()
    click("Settings")
    page.get_by_label("Start", exact=True).fill("08:30")
    click("Save settings")
    page.reload()
    expect(page.get_by_label("Start", exact=True)).to_have_value("08:30")
    click("Timetable")
    click("New day")
    expect(dialog.get_by_label("Start")).to_have_value("08:30")
    save()
    click("Edit day")
    fill("End", "18:00")
    save()
    click("New slot")
    fill("Title", "Morning")
    fill("To", "10:00")
    dialog.get_by_label("Write docs").check()
    save()
    click("Edit slot")
    expect(dialog.get_by_label("Write docs")).to_be_checked()
    fill("Title", "Focus")
    save()
    click("Home")
    expect(page.get_by_text("Focus", exact=False).first).to_be_visible()
    page.set_viewport_size({"width":390,"height":844})
    page.reload()
    expect(page.get_by_text("Write docs", exact=False).first).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.set_viewport_size({"width":1280,"height":800})
    click("Timetable")
    delete("slot")
    delete("day")
    click("Agendas")
    delete("agenda")
    click("Projects")
    delete("project")
    expect(page.get_by_text("No projects yet.")).to_be_visible()
    # Finish a synthetic tool call after the user has switched views.
    requests = []
    page.route("**/api/chat/stream", lambda route: requests.append(route))
    click("Chat")
    page.locator("textarea").fill("Add a task")
    with page.expect_request("**/api/chat/stream"):
        click("Send")
    click("Tasks")
    expect(page.get_by_text("Write docs", exact=True)).to_be_visible()
    assert requests
    response = page.request.post(base + "/api/tasks", data={"tasks": [{"title": "From chat"}]})
    assert response.ok
    requests[0].fulfill(content_type="application/x-ndjson", body='{"type":"done","prompt_id":"test"}\n')
    expect(page.get_by_text("From chat", exact=True)).to_be_visible()
    page.go_back()
    expect(page.locator("textarea")).to_be_visible()
    page.go_forward()
    expect(page.get_by_text("From chat", exact=True)).to_be_visible()
    click("Memory")
    click("New memory")
    fill("Title", "Neptune")
    fill("Content", "Release on Friday")
    save()
    page.get_by_label("Search memories").fill("Neptune")
    expect(page.get_by_text("Release on Friday", exact=True)).to_be_visible()
    click("Edit memory")
    fill("Content", "Release on Tuesday")
    save()
    expect(page.get_by_text("Release on Tuesday", exact=True)).to_be_visible()
    delete("memory")
    expect(page.get_by_text("No matching memories.")).to_be_visible()
    click("Enable summaries")
    click("Sync now")
    click("Pause summaries")
    expect(page.get_by_role("button", name="Enable summaries")).to_be_visible()
    click("Tasks")
    click("New")
    page.locator("#task-title").fill("Daily review")
    page.locator('input[type="datetime-local"]').last.fill("2024-01-01T10:00")
    page.get_by_label("Minutes", exact=True).fill("25")
    page.get_by_label("Repeat on completion").select_option("daily")
    page.get_by_label("Reminder", exact=True).select_option(label="15 min before")
    click("Create")
    expect(page.get_by_text("Reminder · Daily review",exact=False)).to_be_visible()
    click("Dismiss")
    expect(page.get_by_role("button",name="Dismiss")).to_have_count(0)
    page.get_by_title("Mark complete",exact=True).last.click()
    expect(page.get_by_text("Daily review",exact=True)).to_have_count(2)
    click("Analytics")
    expect(page.get_by_text("Daily review",exact=True).first).to_be_visible()
    with page.expect_download() as download:
        click("Download report")
    assert "Daily review" in download.value.path().read_text(encoding="utf-8")
    click("Previous week")
    click("This week")
    click("Suggestions")
    page.get_by_label("Plan date").fill("2095-01-10")
    click("Preview plan")
    click("Apply plan")
    expect(page.get_by_text("slots to your timetable",exact=False)).to_be_visible()
    click("Projects")
    click("New project")
    fill("Title", "Sources")
    save()
    click("Chat")
    page.unroute("**/api/chat/stream")
    page.route("**/api/chat/stream",lambda route:route.fulfill(
        content_type="application/x-ndjson",
        body='{"type":"token","text":"Source material"}\n{"type":"done","prompt_id":"test"}\n'))
    page.locator("textarea").fill("Research")
    click("Send")
    page.get_by_role("button",name="Save to project").last.click()
    dialog.get_by_label("Project",exact=True).select_option(label="Sources")
    fill("Research title","Reference")
    save()
    click("Projects")
    page.get_by_text("Reference",exact=True).click()
    expect(page.get_by_text("Source material",exact=True)).to_be_visible()
    click("Create task")
    save()
    expect(page.get_by_text("Created task for Reference")).to_be_visible()
    delete("research")
    assert not errors, errors


def main():
    with tempfile.TemporaryDirectory() as temp, socket.socket() as sock:
        platformdirs.user_cache_path = lambda app: Path(temp)
        platformdirs.user_cache_dir = lambda app: temp
        db.db = create_engine(f"sqlite:///{temp}/test.db")
        event.listen(db.db, "connect", db._enable_sqlite_foreign_keys)
        from syfu.main import app
        app.mount("/", StaticFiles(directory=Path(__file__).parents[1]/"dist", html=True))
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        thread = threading.Thread(target=server.run, kwargs={"sockets":[sock]})
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.05)
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel=os.getenv("BROWSER_CHANNEL","chrome"))
                page = browser.new_page()
                try:
                    workflows(page, f"http://127.0.0.1:{sock.getsockname()[1]}")
                    print("Dashboard workflows passed")
                except Exception:
                    print(ascii(page.locator("body").inner_text()[-550:]))
                    raise
                finally:
                    browser.close()
        finally:
            server.should_exit = True
            thread.join()
            db.db.dispose()


if __name__ == "__main__":
    main()
