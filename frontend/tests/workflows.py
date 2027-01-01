"""Build frontend first, then run with backend Python and Playwright Chrome."""
import os
import socket
import tempfile
import threading
import time
from unittest.mock import patch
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
    page.route("https://i.ytimg.com/**", lambda r: r.fulfill(status=404))
    with patch("syfu.api.routers.discovery.DDGS") as provider, patch(
        "syfu.api.routers.discovery.uploads", return_value=[]
    ):
        provider.return_value.videos.return_value = [
            {"title": name, "content": "https://www.youtube.com/watch?v=" + key,
             "duration": "9:52" if name.startswith("Vector") else "1:00:00",
             "published": "2d ago" if name.startswith("Vector") else "2018-01-01",
             "uploader": "3Blue1Brown" if name.startswith("Vector") else "Other"}
            for name, key in [("Vector basics", "abcdefghijk"), ("Matrix basics", "12345678901")]
        ]
        page.get_by_role("link", name="Videos & interests").click()
        page.get_by_label("Suggest videos on Home").check()
        page.get_by_label("Interests", exact=True).fill("Math, math")
        page.get_by_label("YouTube channels").fill("3Blue1Brown")
        page.get_by_label("Project · Beta").check()
        page.get_by_label("Agenda · Publish").check()
        click("Save video preferences")
        expect(page.get_by_text("Video preferences saved.")).to_be_visible()
        click("Home")
        expect(page.get_by_text("Math · 3Blue1Brown")).to_be_visible()
        provider.assert_not_called()
        click("Find videos")
        expect(page.get_by_text("Recent", exact=True)).to_be_visible()
        expect(page.get_by_text("Earlier", exact=True)).to_be_visible()
        page.get_by_label("Newest first").check()
        expect(page.get_by_role("article").first).to_contain_text("Vector basics")
        expect(page.get_by_role("article").first.locator("img")).to_have_count(0)
        page.get_by_label("Video length").select_option(label="Up to 10 min")
        expect(page.get_by_role("article")).to_have_count(1)
        page.get_by_label("Video length").select_option(label="Any length")
        page.get_by_label("My channels only").check()
        expect(page.get_by_role("article")).to_have_count(1)
        page.get_by_label("My channels only").uncheck()
        expect(page.get_by_role("article")).to_have_count(2)
        page.get_by_role("article").filter(has_text="Vector basics").get_by_text("Save video").click()
        expect(page.get_by_text("Watch later (1)")).to_be_visible()
        click("Hide")
        expect(page.get_by_text("Matrix basics", exact=False)).to_have_count(0)
        page.reload()
        click("Watch later (1)")
        page.get_by_text("Summary, schedule & feedback").click()
        with patch("syfu.provider.read_key", return_value="test"), patch(
            "syfu.api.routers.videos.genai.Client"
        ) as mock:
            mock.return_value.__enter__.return_value.models.generate_content.return_value.text = "Vector recap"
            click("Summarize video")
            expect(page.get_by_text("Vector recap")).to_be_visible()
        click("Find free time")
        expect(page.get_by_text("Add to timetable")).to_be_visible()
        click("Cancel")
        expect(page.get_by_role("link", name="Vector basics")).to_have_attribute(
            "href", "https://www.youtube.com/watch?v=abcdefghijk")
        click("Remove")
        expect(page.get_by_text("Watch later (0)")).to_be_visible()
        click("For you")
        click("Find videos")
        page.get_by_text("Summary, schedule & feedback").click()
        click("Useful")
        expect(page.get_by_text("Feedback saved.", exact=False)).to_be_visible()
        click("Settings")
        page.get_by_role("link", name="Videos & interests").click()
        click("Reset viewing feedback (1)")
        expect(page.get_by_text("Reset viewing feedback", exact=False)).to_have_count(0)
        click("Reset hidden videos (1)")
        expect(page.get_by_text("Reset hidden videos", exact=False)).to_have_count(0)
        page.get_by_label("Suggest videos on Home").uncheck()
        click("Save video preferences")
        expect(page.get_by_text("Video preferences saved.")).to_be_visible()
        click("Home")
        expect(page.get_by_text("Workspace overview")).to_be_visible()
        expect(page.get_by_text("Set up suggestions")).to_have_count(0)
        expect(page.get_by_text("Find videos")).to_have_count(0)
    click("Timetable")
    click("Quarters")
    page.get_by_label("Quarter date").fill("2096-02-03")
    click("Quarter settings")
    page.get_by_label("Q1 name").fill("Deep work")
    click("Save quarter settings")
    expect(page.get_by_text("Q1 · Deep work")).to_be_visible()
    page.get_by_label("Q1 goal").fill("Finish docs")
    click("Save daily goals")
    page.get_by_label("Open task",exact=True).select_option(label="Write docs")
    page.get_by_label("Minutes",exact=True).fill("35")
    click("Assign task")
    expect(page.get_by_text("Write docs · 35m")).to_be_visible()
    page.get_by_label("Drag Write docs").drag_to(page.get_by_text("Q2 · Build", exact=True))
    expect(page.get_by_label("Move Write docs")).to_have_value("1")
    click("Timeline")
    expect(page.get_by_text("Flexible tasks",exact=False)).to_be_visible()
    click("Open quarters")
    expect(page.get_by_label("Q1 goal")).to_have_value("Finish docs")
    page.get_by_label("Move Write docs").select_option(label="Unassign")
    expect(page.get_by_label("Move Write docs")).to_have_count(0)
    click("Today")
    click("Timeline")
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
    requests[0].fulfill(content_type="application/x-ndjson", body="\n".join([
        '{"type":"tool","id":"call1","name":"create_tasks","phase":"running","input":"Sample input"}',
        '{"type":"tool","id":"call1","name":"create_tasks","phase":"done","result":"Task saved"}',
        '{"type":"token","text":"Your task is ready"}',
        '{"type":"done","prompt_id":"test"}'
    ]))
    expect(page.get_by_label("Unread chat reply")).to_be_visible()
    expect(page.get_by_text("From chat", exact=True)).to_be_visible()
    page.go_back()
    expect(page.locator("textarea")).to_be_visible()
    expect(page.get_by_text("Your task is ready")).to_be_visible()
    expect(page.get_by_label("Unread chat reply")).to_have_count(0)
    expect(page.get_by_text("Task saved",exact=True)).to_be_visible()
    expect(page.get_by_text("Sample input",exact=True)).to_be_visible()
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
    workspace_features(page, base)
    assert not errors, errors


def workspace_features(page, base):
    dialog = page.get_by_role("dialog")
    def click(label):
        page.get_by_role("button", name=label, exact=True).click()
    page.keyboard.press("Alt+n")
    dialog.get_by_label("Title").fill("Quick test")
    dialog.get_by_role("button", name="Save").click()
    expect(page.get_by_text("Task added")).to_be_visible()
    page.keyboard.press("Control+k")
    dialog.get_by_label("Search workspace").fill("Quick test")
    dialog.get_by_role("button", name="Quick test tasks").click()
    expect(page.locator("[data-found]")).to_contain_text("Quick test")
    click("Quick capture")
    dialog.get_by_label("Save as").select_option(label="Idea in Memory")
    dialog.get_by_label("Title").fill("Quick thought")
    dialog.get_by_role("button", name="Save").click()
    expect(page.get_by_text("Idea saved in Memory")).to_be_visible()
    click("Dismiss notice")
    click("Notifications")
    expect(page.get_by_role("heading", name="Notifications")).to_be_visible()
    click("Close")
    click("Focus timer")
    dialog.get_by_role("button", name="Start").click()
    expect(dialog.get_by_text("24:59")).to_be_visible()
    click("Pause")
    click("Reset")
    page.keyboard.press("Escape")
    click("Home")
    click("Customize")
    page.get_by_role("checkbox", name="Schedule").locator("../..").drag_to(
        page.get_by_role("checkbox", name="Overview").locator("../.."))
    expect(page.get_by_role("button", name="Move Schedule up")).to_be_disabled()
    click("Move Schedule down")
    click("Move Schedule up")
    page.get_by_role("checkbox", name="Overview").uncheck()
    page.reload()
    click("Customize")
    expect(page.get_by_role("checkbox", name="Overview")).not_to_be_checked()
    expect(page.get_by_role("button", name="Move Schedule up")).to_be_disabled()
    click("Reset layout")
    click("Done")
    click("Settings")
    page.get_by_role("link", name="Appearance").click()
    page.get_by_label("Theme").select_option("light")
    click("Mint")
    page.reload()
    expect(page.locator("html")).to_have_attribute("data-theme", "light")
    expect(page.get_by_role("button", name="Mint")).to_have_attribute("aria-pressed", "true")
    page.get_by_label("Theme").select_option("dark")
    click("Analytics")
    page.route("**/week/review?*", lambda r: r.fulfill(json={"review":"Mock review"}))
    click("Generate AI review")
    expect(page.get_by_text("Mock review")).to_be_visible()
    check_widths(page, base)
    page.keyboard.press("Control+/")
    expect(dialog.get_by_text("Ctrl K")).to_be_visible()
    page.keyboard.press("Escape")
    page.keyboard.press("Alt+1")
    expect(page.get_by_text("Workspace overview")).to_be_visible()
    page.clock.install()
    page.reload()
    click("Focus timer")
    dialog.get_by_role("button", name="Start").click()
    page.clock.fast_forward(1501000)
    expect(dialog.get_by_text("05:00")).to_be_visible()
    click("Close")
    expect(page.get_by_text("Focus complete", exact=False)).to_be_visible()


def check_widths(page, base):
    failures = []
    for width in [320,390,1024,1366]:
        page.set_viewport_size({"width":width,"height":800})
        for name in "home tasks agendas projects timetable chat memory settings suggestions analytics".split():
            page.goto(base + "/#/dashboard/" + name)
            expect(page.locator("h1").first).to_have_text(name, ignore_case=True)
            page.wait_for_timeout(300)
            problem = page.locator(".workspace-content").evaluate("""el => {
                const nested = [...el.querySelectorAll('div,section,form,fieldset,nav,article')].filter(c =>
                    c.clientWidth && c.scrollWidth > c.clientWidth + 3 && !c.closest('.overflow-x-auto')
                    && !c.classList.contains('truncate'))
                if (nested.length) return nested.slice(0,3).map(c=>[c.className,c.scrollWidth-c.clientWidth])
                if (el.scrollWidth <= el.clientWidth + 1) return ''
                return [el.scrollWidth-el.clientWidth,...Array.from(el.querySelectorAll('*'))
                    .filter(c=>c.getBoundingClientRect().right>el.getBoundingClientRect().right+1)
                    .slice(0,4).map(c=>c.tagName+' '+c.className)]
            }""")
            if problem:
                failures.append((width,name,problem))
    assert not failures, failures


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
