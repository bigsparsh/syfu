"""Bounded chat reads and explicit, user-reviewed workspace commands."""
import json
import secrets
from threading import Lock
from time import monotonic
from datetime import date, datetime, time, timedelta
from uuid import UUID

from fastapi import APIRouter, HTTPException
from fastapi.encoders import jsonable_encoder
from langchain_core.tools import tool
from pydantic import BaseModel, ConfigDict

router = APIRouter()
_pending: dict[str, tuple[float, "Command"]] = {}
_lock = Lock()


def page(value, query, offset):
    if offset < 0:
        raise ValueError
    data = jsonable_encoder(value)
    if isinstance(data, list) and query:
        data = [row for row in data if query.casefold() in json.dumps(row, ensure_ascii=False).casefold()]
    raw = json.dumps(data, ensure_ascii=False)
    end = offset + 6000
    return json.dumps(dict(data=raw[offset:end], next_offset=end if end < len(raw) else None),
                      ensure_ascii=False)


@tool
def workspace_info(section: str, prompt_id: str, query: str = "", key: str = "",
                   day: str = "", start: str = "09:00", end: str = "17:00",
                   offset: int = 0) -> str:
    """Read a section. notes, research (key=project UUID), picks, saved, ratings support query.
    Also display (theme, work hours and layout), memory_status, video_settings, model_status, alerts, jobs (local reminder queue), week, quarter_board, quarter_plan,
    day_plan, video_plan (key=video ID). Plans are previews. Use YYYY-MM-DD, local HH:MM.
    Repeat with next_offset to read more. Use actions for reviewed commands and their fields.
    """
    from syfu import automation, memory, provider, quarters
    from syfu.api.routers import discovery, videos

    try:
        when = date.fromisoformat(day) if day else date.today()
        if section == "display":
            from syfu.schemas.chat import display
            data = display.get()
        elif section == "actions":
            data = COMMANDS
        elif section in ("notes", "memory_status"):
            status = memory.browse()
            notes = status.pop("notes")
            data = [n for n in notes if n["mode"] != "excluded"] if section == "notes" else status
        elif section == "research":
            data = automation.research(UUID(key))
        elif section in ("picks", "saved", "video_settings"):
            feed = discovery.read()
            data = feed[section] if section != "video_settings" else {
                k: v for k, v in feed.items() if k not in ("picks", "saved")}
        elif section == "ratings":
            data = discovery.history()
        elif section == "model_status":
            data = provider.status()
        elif section == "jobs":
            from syfu import jobs
            data = [row for row in jobs.queue() if not row["kind"].startswith("Calendar ")]
        elif section == "alerts":
            data = automation.alerts()
        elif section == "week":
            data = automation.week(when)
        elif section == "quarter_board":
            data = quarters.read(when)
        elif section == "quarter_plan":
            data = quarters.plan(when)
        elif section == "day_plan":
            data = automation.plan(automation.Proposal(day=when, start=start, end=end))
        elif section == "video_plan":
            data = videos.schedule(key, videos.Window(start=start, end=end))
        else:
            return "Error: Unknown workspace section."
        return page(data, query, offset)
    except HTTPException as exc:
        return "Error: " + str(exc.detail)
    except (ValueError, TypeError):
        return "Error: Check the date, time, key and page offset."


COMMANDS = {
    "display": "all fields from display: mode (dark/light/system), accent (Periwinkle/Mint/Peach/Rose), start, end, compact, collapsed",
    "schedule_reminder": "title, time (local HH:MM or HH:MM:SS), optional date (YYYY-MM-DD), repeat (once, daily, weekdays or weekly). Alternatively use at (future local YYYY-MM-DDTHH:MM) instead of time and date",
    "create_note": "title, body",
    "replace_note": "key, title, body",
    "delete_note": "key",
    "memory_sync": "enabled (boolean)",
    "save_research": "project_id, title, body",
    "delete_research": "key (research UUID)",
    "apply_day_plan": "day, start, end, accept (exact preview entries)",
    "quarter_goals": "day, goals (array of four strings)",
    "quarter_settings": "weekday, weekend (four {name,start,end} each), rollover, notify, balance",
    "apply_quarter_plan": "day, moves (array of {id,q:0-3,estimate})",
    "ai_quarter_plan": "day (sends task data to AI for preview)",
    "ai_week_review": "day (sends aggregate counts to AI)",
    "video_settings": "enabled, interests, channels, goals (include all three arrays)",
    "find_videos": "optional topic and channel arrays of approved terms",
    "save_video": "key",
    "remove_video": "key",
    "hide_video": "key",
    "rate_video": "key, weight (1 or -1)",
    "reset_ratings": "",
    "restore_hidden": "",
    "ai_video_summary": "key",
    "schedule_video": "key, start, end, confirm (exact preview timestamp)",
    "change_model": "model (empty for default)",
    "google_publish": "account (email), service, title, text. Optional key, etag, to, start, end, meet, due, done. Gmail sends immediately after approval.",
    "meeting_suggestion": "account, day, minutes (checks local schedule and synced calendars)",
    "google_attach": "account, service, key, attachment",
    "google_remember": "account, service, key, title, text",
    "google_assist": "account, service, key (sends content to AI)",
}


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: str
    params: dict


def google_account(account, service):
    from syfu.tools.google import _matches
    matches = _matches(service, account) if isinstance(account, str) and account else []
    if len(matches) != 1:
        raise ValueError
    return matches[0]


def reminder_params(params, now=None):
    """Resolve local wall time once so approval schedules exactly the displayed job."""
    now = now or datetime.now()
    p = dict(params)
    if set(p) - {"title", "at", "date", "time", "daily", "repeat", "recurrence"}:
        raise ValueError("Use title, time, optional date, and repeat.")
    title = p.get("title")
    if not isinstance(title, str) or not 1 <= len(title.strip()) <= 120:
        raise ValueError("Provide a reminder title of 1 to 120 characters.")
    repeats = [p[k] for k in ("repeat", "recurrence") if k in p]
    if "daily" in p:
        if type(p["daily"]) is not bool:
            raise ValueError("Use true or false for daily.")
        repeats.append("daily" if p["daily"] else "once")
    repeats = [str(v).strip().lower() for v in repeats] or ["once"]
    repeat = repeats[0]
    if len(set(repeats))!=1 or repeat not in ("once","daily","weekdays","weekly"):
        raise ValueError("Choose one repeat frequency: once, daily, weekdays, or weekly.")
    if "at" in p and ("date" in p or "time" in p):
        raise ValueError("Use either at or a local time and optional date.")
    value = p.get("time",p.get("at"))
    if not isinstance(value,str) or not value.strip():
        raise ValueError("Provide a local time such as 19:40.")
    value = value.strip()
    if "at" in p and len(value)>10 and value[10] in ("T"," "):
        try:
            at = datetime.fromisoformat(value)
        except ValueError:
            raise ValueError("Use a local date and time like YYYY-MM-DDTHH:MM.") from None
    else:
        try:
            day = date.fromisoformat(p["date"]) if "date" in p else now.date()
            try:
                clock = time.fromisoformat(value)
            except ValueError:
                clock = datetime.strptime(value.upper().replace(" ",""),"%I:%M%p").time()
        except (ValueError,TypeError):
            raise ValueError("Use local time HH:MM or HH:MM:SS and optional date YYYY-MM-DD.") from None
        if clock.tzinfo is not None:
            raise ValueError("Use local time without a UTC offset.")
        if repeat=="weekly" and "date" not in p:
            raise ValueError("Ask which day to start the weekly alert and include its date.")
        at = datetime.combine(day,clock)
        if "date" not in p and at<=now:
            at += timedelta(days=1)
    if at.tzinfo is not None or at.microsecond:
        raise ValueError("Use local time without a UTC offset or fractional seconds.")
    if at<=now:
        raise ValueError("That local date and time has passed. Supply a future date or just a time for the next occurrence.")
    if repeat=="weekdays" and at.weekday()>=5:
        at += timedelta(days=7-at.weekday())
    return dict(title=title.strip(),at=at.isoformat(),repeat=repeat)


def prepare(command):
    """Build a callable without performing a write or invoking an external provider."""
    from syfu import automation, memory, provider, quarters
    from syfu.api.routers import discovery, videos

    action, p = command.action, command.params
    if action not in COMMANDS:
        raise ValueError
    if action in {"replace_note", "delete_note", "delete_research", "save_video", "remove_video",
                  "hide_video", "rate_video", "ai_video_summary", "schedule_video"}:
        if not isinstance(p.get("key"), str) or not p["key"].strip():
            raise ValueError
    if action == "rate_video" and (type(p.get("weight")) is not int or p["weight"] not in (-1, 1)):
        raise ValueError
    if action == "schedule_reminder":
        from syfu import jobs
        reminder = jobs.Job(**p)
        return lambda: jobs.create(reminder)
    if action == "display":
        from syfu.schemas.chat import Display
        settings = Display.model_validate(p, strict=True)
        if settings.start >= settings.end:
            raise ValueError
        return lambda: settings
    if action == "meeting_suggestion":
        from syfu.google_actions import meeting
        account = google_account(p["account"], "calendar")
        day = date.fromisoformat(p["day"])
        if type(p["minutes"]) is not int or not 5 <= p["minutes"] <= 480:
            raise ValueError
        return lambda: meeting(account["id"], day, p["minutes"])
    if action.startswith("google_"):
        from syfu import google_actions as google
        service = p["service"]
        account = google_account(p["account"], service)
        flags = account["permissions"][service]
        fields = {k: v for k, v in p.items() if k not in ("account", "service")}
        if "confirmed" in fields or fields.keys() - google.Action.model_fields.keys():
            raise ValueError
        item = google.Action(**fields)
        if action == "google_publish":
            if not flags.get("write") or service == "photos":
                raise ValueError
            item.confirmed = True
        elif not item.key or (action == "google_assist" and not flags.get("content")):
            raise ValueError
        if action == "google_remember" and not flags.get("memory"):
            raise ValueError
        handler = {"google_publish": google.publish, "google_attach": google.attach,
                   "google_remember": google.remember, "google_assist": google.assist}[action]
        return lambda: handler(account["id"], service, item)
    if action in ("create_note", "replace_note"):
        note = memory.Note(**p)
        if action == "create_note":
            return lambda: memory.create(note)
        key = p["key"]
        return lambda: memory.update(key, note, p["version"])
    if action == "delete_note":
        return lambda: memory.forget(p["key"], p["version"])
    if action == "memory_sync":
        if not isinstance(p["enabled"], bool):
            raise ValueError
        return lambda: memory.sync(p["enabled"])
    if action == "save_research":
        capture = automation.Capture(**p)
        return lambda: automation.capture(capture)
    if action == "delete_research":
        return lambda: automation.remove(UUID(p["key"]))
    if action == "apply_day_plan":
        plan = automation.Proposal(**p)
        if not plan.accept:
            raise ValueError
        return lambda: automation.plan(plan)
    if action == "quarter_settings":
        settings = quarters.Settings(**p)
        if settings.model_fields_set != set(quarters.Settings.model_fields):
            raise ValueError
        return lambda: quarters.save_settings(settings)
    if action in ("quarter_goals", "apply_quarter_plan", "ai_quarter_plan", "ai_week_review"):
        day = date.fromisoformat(p["day"])
        if action == "quarter_goals":
            goals = quarters.Goals(**p)
            return lambda: quarters.save_goals(day, goals)
        if action == "apply_quarter_plan":
            moves = [quarters.Move(**m) for m in p["moves"]]
            return lambda: quarters.move(day, moves, planned=True)
        if action == "ai_week_review":
            return lambda: automation.review_week(day)
        return lambda: quarters.plan(day, ai=True)
    if action == "video_settings":
        feed = discovery.Settings(**p)
        if "goals" not in p:
            raise ValueError
        return lambda: discovery.configure(feed)
    if action == "find_videos":
        for name, limit in (("topic", 24), ("channel", 12)):
            terms = p.get(name, [])
            if not isinstance(terms, list) or len(terms) > limit or not all(isinstance(x, str) for x in terms):
                raise ValueError
        return lambda: discovery.refresh(p.get("topic"), p.get("channel"))
    if action in ("save_video", "remove_video", "hide_video"):
        return lambda: discovery.feedback(action.split("_")[0], p["key"])
    if action == "rate_video":
        return lambda: discovery.watch(p["key"], p["weight"])
    if action == "reset_ratings":
        return discovery.reset_ratings
    if action == "restore_hidden":
        return lambda: discovery.feedback("reset", "hidden")
    if action == "ai_video_summary":
        return lambda: videos.summary(p["key"])
    if action == "schedule_video":
        window = videos.Window(**p)
        if not window.confirm:
            raise ValueError
        return lambda: videos.schedule(p["key"], window)
    if action == "change_model":
        if set(p) != {"model"}:
            raise ValueError
        model = provider.Settings(**p)
        return lambda: provider.configure(model)
    raise ValueError


@tool
def propose_action(action: str, params_json: str, prompt_id: str) -> str:
    """Prepare one reviewed change. First read workspace_info actions. Pass a JSON object string.
    For a notification job use schedule_reminder with {"title":"Dinner","time":"19:40","repeat":"daily"}.
    Local time alone selects the next occurrence. Include date YYYY-MM-DD for a specific day.
    This never executes the action. Tell the user to check the card and approve it in chat.
    """
    try:
        command = Command(action=action, params=json.loads(params_json))
        if action == "schedule_reminder":
            try:
                command.params = reminder_params(command.params)
            except (ValueError, OverflowError) as exc:
                return f"Error: {exc} Use schedule_reminder for this alert. Do not create a task or calendar block."
        if action in ("replace_note", "delete_note"):
            from syfu.memory import note_version
            command.params["version"] = note_version(command.params["key"])
        prepare(command)
        token = secrets.token_urlsafe()
        result = json.dumps(dict(**command.model_dump(), token=token), ensure_ascii=False)
        if len(result) <= 30000:
            with _lock:
                now = monotonic()
                for old, (expires, _) in list(_pending.items()):
                    if expires <= now or len(_pending) >= 100:
                        del _pending[old]
                _pending[token] = (now + 900, command)
            return result
    except (KeyError, TypeError, ValueError, HTTPException):
        pass
    if action == "schedule_reminder":
        return 'Error: Use a JSON object with title, time (HH:MM), and repeat (once, daily, weekdays, weekly).'
    return "Error: Check the action, fields, length and permissions."


class Review(BaseModel):
    token: str
    command: Command


@router.post("/chat/review")
def review(request: Review):
    token, command = request.token, request.command
    with _lock:
        entry = _pending.pop(token, None)
    if not entry or entry[0] <= monotonic() or entry[1] != command:
        raise HTTPException(409, "Expired or already reviewed. Ask for a fresh proposal.")
    try:
        execute = prepare(command)
        result = execute()
    except (KeyError, TypeError, ValueError):
        raise HTTPException(422, "Check the action fields and current permissions.") from None
    show = command.action.startswith("ai_") or command.action in ("google_assist", "google_publish", "display", "meeting_suggestion")
    return {"completed": True, "result": result if show else None}


WORKSPACE_TOOLS = [workspace_info, propose_action]
