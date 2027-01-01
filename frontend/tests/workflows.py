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
        if label.startswith(("Edit ", "Delete ")) or label in ("Create task", "Remove", "Hide"):
            kind = {"Create task": "Research", "Remove": "Video", "Hide": "Video"}.get(
                label, label.split()[-1].title())
            page.get_by_role("button", name=kind + " actions", exact=True).click()
            page.get_by_role("menuitem", name=label, exact=True).click()
            return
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
    page.emulate_media(reduced_motion="no-preference")
    page.get_by_role("tab", name="Monthly").click()
    expect(page.get_by_role("tab", name="Monthly")).to_have_attribute("aria-selected", "true")
    assert page.locator(".periods").evaluate("""el => el.getAnimations({subtree:true})
        .some(a => a.effect.pseudoElement === '::after')""")
    page.emulate_media(reduced_motion="reduce")
    page.get_by_role("tab", name="Weekly").click()
    page.wait_for_timeout(300)
    assert not page.locator(".periods").evaluate("el => el.getAnimations({subtree:true}).length")
    click("New agenda")
    assert page.get_by_role("dialog").evaluate("el => getComputedStyle(el).animationName === 'none'")
    page.emulate_media(reduced_motion="no-preference")
    fill("Title", "Publish")
    fill("Description", "Release")
    dialog.get_by_label("Project").select_option(label="Beta")
    save()
    click("Edit agenda")
    dialog.get_by_label("Period").select_option("monthly")
    save()
    expect(page.get_by_text("monthly Beta")).to_be_visible()
    expect(page.get_by_role("tab", name="Monthly")).to_have_attribute("aria-selected", "true")
    page.get_by_role("tab", name="Weekly").click()
    expect(page.get_by_text("Publish", exact=True)).to_have_count(0)
    page.keyboard.press("End")
    click("New agenda")
    expect(dialog.get_by_label("Period")).to_have_value("yearly")
    page.keyboard.press("Escape")
    page.keyboard.press("Control+k")
    dialog.get_by_label("Search workspace").fill("Publish")
    dialog.get_by_role("button", name="Publish agendas").click()
    expect(page.get_by_role("tab", name="Monthly")).to_have_attribute("aria-selected", "true")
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
        page.set_viewport_size({"width": 1920, "height": 690})
        page.reload()
        expect(page.get_by_role("article").first).to_be_visible()
        assert page.evaluate("""() => {
            const scroller = document.querySelector('.workspace-content')
            const content = document.querySelector('[data-page="home"]')
            window.scrollTo(0, 100)
            scroller.scrollTop = 100
            return window.scrollY === 0 && document.documentElement.scrollHeight === innerHeight
                && scroller.scrollTop > 0 && scroller.clientWidth - content.clientWidth <= 60
        }""")
        page.set_viewport_size({"width": 1280, "height": 800})
        click("YouTube")
        click("Find recommendations for")
        page.get_by_role("checkbox", name="Math", exact=True).check()
        page.get_by_role("checkbox", name="Publish", exact=True).check()
        page.get_by_role("checkbox", name="3Blue1Brown", exact=True).check()
        provider.return_value.videos.reset_mock()
        click("Find videos")
        expect(page.get_by_role("button", name="Find videos")).to_be_enabled()
        assert sorted(c.args[0] for c in provider.return_value.videos.call_args_list) == ["3Blue1Brown", "Math", "Publish"]
        click("Remove topic Publish")
        click("Remove channel 3Blue1Brown")
        provider.return_value.videos.reset_mock()
        click("Find videos")
        expect(page.get_by_role("button", name="Find videos")).to_be_enabled()
        assert [call.args[0] for call in provider.return_value.videos.call_args_list] == ["Math"]
        page.get_by_label("Search this list").fill("matrix")
        expect(page.get_by_role("article")).to_have_count(1)
        click("Clear filters")
        page.get_by_label("Upload age").select_option(label="Recent")
        expect(page.get_by_role("article")).to_have_count(1)
        click("Clear filters")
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
        page.get_by_role("article").filter(has_text="Vector basics").get_by_role("button", name="Video actions").click()
        page.get_by_role("menuitem", name="Save video").click()
        expect(page.get_by_text("Watch later (1)")).to_be_visible()
        click("Hide")
        expect(page.get_by_text("Matrix basics", exact=False)).to_have_count(0)
        page.reload()
        click("Watch later (1)")
        page.get_by_label("Time available").select_option(label="15 minutes")
        expect(page.get_by_text("1 video · 10m")).to_be_visible()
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
        click("Rated (1)")
        expect(page.get_by_role("article")).to_have_count(1)
        page.get_by_label("Useful only").check()
        expect(page.get_by_role("article")).to_contain_text("Useful")
        provider.return_value.videos.return_value = [
            dict(title=f"Math lesson {i}", content=f"https://youtu.be/{i:011d}", duration="12:10")
            for i in range(24)
        ]
        click("For you")
        click("Find videos")
        expect(page.get_by_role("article")).to_have_count(18)
        for width in (1920, 1024, 390, 320):
            page.set_viewport_size({"width": width, "height": 850})
            assert page.locator(".video-library").evaluate("""el => {
                const fields = [...el.querySelectorAll('#topic-toggle,select,input[type=search]')]
                const rects = fields.map(f => f.getBoundingClientRect())
                return rects.length === 4 && rects.every(r => r.width <= 360 && r.right <= innerWidth)
                    && Math.abs(rects[2].top - rects[3].top) < 2 && el.scrollWidth <= el.clientWidth
            }""")
        page.set_viewport_size({"width": 1280, "height": 800})
        click("Home")
        expect(page.get_by_role("article")).to_have_count(3)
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
    expect(page.locator(".progress-track")).to_have_count(8)
    assert page.locator(".progress-track").evaluate_all("""bars => bars.every(el => {
        const css = getComputedStyle(el)
        return css.appearance === 'none' && parseFloat(css.borderRadius) >= el.clientHeight / 2
            && el.clientHeight === 8 && el.hasAttribute('aria-label')
    })""")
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
    page.locator(".interval.slot").click(button="right")
    page.get_by_role("menuitem", name="Edit slot").click()
    expect(dialog.get_by_label("Write docs")).to_be_checked()
    fill("Title", "Focus")
    save()
    page.locator(".interval.slot").click()
    expect(page.locator(".lane-details")).to_contain_text("Focus")
    page.locator(".interval.slot").click()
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
    import json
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
        json.dumps(dict(type="tool", id="card", name="propose_action", phase="done",
                        reviewToken="mock", result=json.dumps(dict(action="create_note",
                        params=dict(title="Example", body="Review before saving"))))),
        '{"type":"token","text":"Your task is ready"}',
        '{"type":"done","prompt_id":"test"}'
    ]))
    expect(page.get_by_label("Unread chat reply")).to_be_visible()
    expect(page.get_by_text("From chat", exact=True)).to_be_visible()
    page.go_back()
    expect(page.locator("textarea")).to_be_visible()
    expect(page.get_by_text("Your task is ready")).to_be_visible()
    expect(page.get_by_label("Unread chat reply")).to_have_count(0)
    page.locator("summary").filter(has_text="create_tasks").click()
    expect(page.get_by_text("Task saved",exact=True)).to_be_visible()
    expect(page.get_by_text("Sample input",exact=True)).to_be_visible()
    reviews = []
    def approve(route):
        reviews.append(route.request.post_data_json)
        route.fulfill(json={"completed": True})
    page.route("**/api/chat/review", approve)
    expect(page.get_by_role("button", name="Approve and run")).to_be_visible()
    assert not reviews
    click("Approve and run")
    expect(page.get_by_role("log", name="Conversation").get_by_text("Completed", exact=True)).to_be_visible()
    assert len(reviews) == 1 and reviews[0]["command"]["action"] == "create_note"
    page.locator(".chat-composer textarea").fill("Help me plan")
    with page.expect_request("**/api/chat/stream"):
        click("Send")
    questions = [dict(question="Choose a day", kind="single", options=["Monday","Tuesday"]),
                 dict(question="Which topics?", kind="multiple", options=["Music","Reading"]),
                 dict(question="Any constraints?", kind="text", options=[])]
    requests[-1].fulfill(content_type="application/x-ndjson", body="\n".join([
        json.dumps(dict(type="tool", id="ask", name="ask_user", phase="done",
                        result=json.dumps(dict(questions=questions)))),
        json.dumps(dict(type="done", prompt_id="test"))]))
    page.get_by_label("Tuesday",exact=True).check()
    click("Next")
    page.get_by_label("Music",exact=True).check()
    page.get_by_label("Reading",exact=True).check()
    click("Tasks")
    expect(page.get_by_text("From chat", exact=True)).to_be_visible()
    page.go_back()
    expect(page.get_by_label("Music",exact=True)).to_be_checked()
    click("Back")
    expect(page.get_by_label("Tuesday",exact=True)).to_be_checked()
    click("Next")
    click("Next")
    page.get_by_label("Your answer",exact=True).fill("After dinner")
    with page.expect_request("**/api/chat/stream") as answer:
        click("Send answers")
    assert "Music, Reading" in answer.value.post_data_json["message"]
    assert "After dinner" in answer.value.post_data_json["message"]
    assert answer.value.post_data_json["prompt_id"] == "test"
    requests[-1].fulfill(content_type="application/x-ndjson", body='{"type":"token","text":"Plan ready"}\n{"type":"done","prompt_id":"test"}\n')
    expect(page.get_by_text("Plan ready",exact=True)).to_be_visible()
    page.locator("textarea").fill("Long conversation test")
    with page.expect_request("**/api/chat/stream"):
        click("Send")
    import json
    requests[-1].fulfill(content_type="application/x-ndjson", body="\n".join([
        json.dumps(dict(type="token", text="Long reply paragraph.\n\n" * 120)),
        json.dumps(dict(type="done", prompt_id="test")),
    ]))
    expect(page.get_by_role("button", name="Send", exact=True)).to_be_visible()
    log = page.get_by_role("log", name="Conversation")
    for width, height in [(1440, 800), (1280, 650), (390, 740), (320, 520)]:
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_function("""() => {
            const editor = document.querySelector('.chat-composer textarea')
            if (!editor) return false
            const bounds = editor.closest('.chat-grid').getBoundingClientRect()
            return [editor, editor.nextElementSibling].every(el => {
                const r = el.getBoundingClientRect()
                return r.height > 0 && r.bottom <= Math.min(innerHeight, bounds.bottom) &&
                    r.top >= Math.max(0,bounds.top) && r.left >= 0 && r.right <= innerWidth &&
                    el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))
            })
        }""", timeout=5000)
        assert log.evaluate("""el => {
            el.scrollTop = 0
            if (el.clientHeight < 70 || el.scrollTop !== 0) return false
            el.scrollTop = el.scrollHeight
            return el.scrollTop > 100 && el.scrollTop + el.clientHeight >= el.scrollHeight - 1
        }""")
    page.set_viewport_size({"width":1280, "height":800})
    page.go_forward()
    expect(page.get_by_text("From chat", exact=True)).to_be_visible()
    from syfu import memory
    vault = memory.ROOT/"brain"
    (vault/"Notes").mkdir(exist_ok=True)
    (vault/"Notes"/"Test note.md").write_text("## Details\n\n**Local content** and [[index|Return]]")
    (vault/"index.md").write_text("# Directory\n\n[[Notes/Test note#Details|Open test]] and [Read](Notes/Test%20note.md)\n\n[[Missing]]\n\n![remote](https://example.invalid/test.png)")
    click("Memory")
    expect(page.get_by_role("heading",name="Directory")).to_be_visible()
    expect(page.locator(".reader img")).to_have_count(0)
    click("Source")
    expect(page.locator(".reader pre")).to_contain_text("[[Notes/Test note")
    click("Preview")
    page.get_by_role("link",name="Missing",exact=True).click()
    expect(page.get_by_text("Missing or ambiguous link",exact=False)).to_be_visible()
    page.get_by_role("link",name="Open test").click()
    expect(page.locator(".reader strong")).to_have_text("Local content")
    expect(page.get_by_text("Backlinks (1)",exact=True)).to_be_visible()
    click("Back")
    page.get_by_role("link",name="Read",exact=True).click()
    click("Graph")
    click("Open brain/index.md")
    click("Preview")
    expect(page.get_by_role("heading",name="Directory")).to_be_visible()
    page.get_by_label("Memory category").select_option("Notes")
    click("Memory index")
    click("New memory")
    fill("Title", "Neptune")
    fill("Content", "Release on Friday")
    save()
    page.get_by_label("Search memories").fill("Neptune")
    expect(page.get_by_text("Release on Friday", exact=True)).to_be_visible()
    click("Pin for chat")
    expect(page.get_by_role("button",name="Unpin",exact=True)).to_be_visible()
    click("Exclude from chat")
    expect(page.get_by_role("button",name="Allow in chat",exact=True)).to_be_visible()
    click("Allow in chat")
    click("Edit memory")
    fill("Content", "Release on Tuesday")
    save()
    expect(page.get_by_text("Release on Tuesday", exact=True)).to_be_visible()
    delete("memory")
    expect(page.get_by_text("No matching memories.")).to_be_visible()
    click("History")
    page.get_by_role("button", name="Review · Neptune").first.click()
    page.once("dialog", lambda dialog: dialog.accept())
    click("Restore version")
    expect(page.get_by_text("Version restored.",exact=True)).to_be_visible()
    click("Library")
    expect(page.get_by_text("Release on Tuesday", exact=True)).to_be_visible()
    click("History")
    page.once("dialog", lambda dialog: dialog.accept())
    click("Clear history")
    expect(page.get_by_text("Revision history (0)")).to_be_visible()
    click("Processing")
    for button in ("Enable AI previews", "Disable AI previews"):
        page.once("dialog", lambda dialog: dialog.accept())
        click(button)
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
    source = next(n for n in page.request.get(base+"/api/memory").json()["notes"] if n["title"]=="Neptune")
    link = dict(id=source["id"],title="Neptune",updated=source["updated"],reason="matched",
                url="/dashboard/memory?id="+source["id"])
    page.route("**/api/chat/stream",lambda route:route.fulfill(
        content_type="application/x-ndjson",
        body="\n".join(json.dumps(e) for e in [dict(type="sources",sources=[link]),
            dict(type="token",text="Source material"),dict(type="done",prompt_id="test")])))
    page.locator("textarea").fill("Research")
    click("Send")
    message = page.get_by_role("log").get_by_text("Source material", exact=True)
    message.click(button="right")
    expect(page.get_by_role("menuitem", name="Copy message")).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(page.get_by_role("menuitem", name="Save to project")).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.get_by_role("menu")).to_have_count(0)
    message.click(button="right")
    page.get_by_role("menuitem",name="Save to project").click()
    dialog.get_by_label("Project",exact=True).select_option(label="Sources")
    fill("Research title","Reference")
    save()
    page.get_by_text("Memory references (1)",exact=True).click()
    page.get_by_role("link",name="Neptune · matched").click()
    expect(page.get_by_text("Release on Tuesday",exact=True)).to_be_visible()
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
    click("Jobs")
    jobs = page.locator(".jobs")
    local = jobs.get_by_role("article", name="Local summaries")
    ai = jobs.get_by_role("article", name="AI previews")
    expect(ai.get_by_text("Consent required")).to_be_visible()
    local.get_by_role("button", name="Resume").click()
    expect(local.get_by_text("Scheduled", exact=True)).to_be_visible()
    local.get_by_role("button", name="Run now").click()
    expect(local.get_by_text("Queued", exact=True)).to_be_visible()
    local.get_by_role("button", name="Pause").click()
    expect(local.get_by_text("Paused", exact=True)).to_be_visible()
    from background.utils import log
    from syfu.utils.file_handling import create_tool_log
    with patch("background.graph.summarize", side_effect=TimeoutError("offline")) as provider:
        # Start at an eligible event in this disposable workspace.
        create_tool_log("create_tasks","test","ok","preview")
        latest = sorted(log.LOG_FILE_PATH.glob("*.jsonl"))[-1]
        log.acknowledge(dict(last_file=latest.name,last_offset=len(latest.read_bytes().splitlines())-1))
        assert page.request.post(base+"/api/memory/safety/consent?enabled=true").ok
        expect(ai.get_by_text("Paused", exact=True)).to_be_visible()
        page.once("dialog",lambda dialog:dialog.accept())
        ai.get_by_role("button",name="Resume").click()
        expect(ai.get_by_text("Retry scheduled", exact=True)).to_be_visible()
        provider.side_effect = None
        provider.return_value = "One activity"
        ai.get_by_role("button",name="Retry",exact=True).click()
        expect(ai.get_by_text("Review drafts (1)",exact=True)).to_be_visible()
        ai.get_by_role("button",name="Pause").click()
        expect(ai.get_by_text("Paused",exact=True)).to_be_visible()
        assert page.request.post(base+"/api/memory/safety/consent?enabled=false").ok
    jobs.get_by_label("Title",exact=True).fill("Review tomorrow")
    jobs.get_by_label("Repeat",exact=True).select_option("weekly")
    click("Add reminder")
    expect(jobs.get_by_text("Review tomorrow",exact=True)).to_be_visible()
    jobs.get_by_label("Filter alerts").fill("Review tomorrow")
    jobs.get_by_role("button", name="Skip alert").click()
    jobs.get_by_role("button", name="Dismissed",exact=False).click()
    expect(jobs.get_by_text("Review tomorrow",exact=True)).to_be_visible()
    jobs.get_by_role("button", name="Restore",exact=True).click()
    jobs.get_by_role("button", name="Upcoming",exact=False).click()
    page.once("dialog", lambda dialog:dialog.accept())
    jobs.get_by_role("button", name="Delete reminder").click()
    expect(jobs.get_by_text("Review tomorrow",exact=True)).to_have_count(0)
    from datetime import datetime, timedelta
    when = (datetime.now()+timedelta(seconds=9)).isoformat()
    reminder = page.request.post(base+"/api/jobs",data=dict(title="Live alarm", at=when)).json()
    page.add_init_script("""window.popups = []; window.Notification = class {
        static permission = 'granted'
        static async requestPermission() {return 'granted'}
        constructor(title, data) {window.popups.push(data.body)}
    }""")
    page.reload()
    expect(page.locator("h1").first).to_have_text("Jobs")
    click("Enable desktop alerts")
    click("Tasks")
    expect(page.get_by_text("Custom · Live alarm",exact=False)).to_be_visible(timeout=15000)
    page.locator('[aria-label="Due reminders"] .line').filter(has_text="Live alarm").get_by_text("Snooze 10 min").click()
    expect(page.get_by_text("Custom · Live alarm",exact=False)).to_have_count(0)
    assert page.evaluate("window.popups.filter(body => body.includes('Live alarm')).length") == 1
    page.request.delete(base+"/api/jobs/"+reminder["id"])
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
        for name in "home tasks agendas projects timetable jobs chat memory settings suggestions analytics youtube".split():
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
            if name == "timetable" and page.locator(".axis").count():
                assert page.locator(".axis time").evaluate_all("""ticks => ticks.length >= 2 &&
                    ticks.every((tick,i) => tick.clientHeight <= 21 &&
                      (!i || tick.getBoundingClientRect().left > ticks[i-1].getBoundingClientRect().right))""")
            if problem:
                failures.append((width,name,problem))
    assert not failures, failures


def main():
    with tempfile.TemporaryDirectory() as temp, socket.socket() as sock:
        os.environ["SYFU_HOME"] = temp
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
