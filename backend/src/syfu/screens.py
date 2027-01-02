"""Desktop screen sessions with separate local startup preferences."""
import secrets
import threading
import time
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field, model_validator

from syfu import screen_windows as windows
from syfu.screen_archive import Archive
from syfu import accountability, screen_vision, behavior, activity_memory
from syfu.screen_timeline import Filters, timeline, filmstrip
from syfu.screen_context import Processor, grouped


class FrameMark(BaseModel):
    starred: bool
    note: str = Field(default="",max_length=500)


class Budget(BaseModel):
    gib: float = Field(ge=0,le=1048576,allow_inf_nan=False)


class Preferences(BaseModel):
    displays: list[str] = Field(default_factory=list,max_length=64)
    always: bool = False
    idle_minutes: int = Field(default=5,ge=1,le=120)

    @model_validator(mode="before")
    @classmethod
    def upgrade(cls, data):
        if not isinstance(data,dict):
            return data
        values = dict(data)
        if "displays" not in values and values.get("display"):
            values["displays"] = [values.pop("display")]
        if "always" not in values and "start" in values:
            values["always"] = values["start"]==values.get("end")
        return values

    start: str = Field(default="09:00",pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    end: str = Field(default="18:00",pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    blocked: list[str] = Field(default_factory=lambda:["1password.exe","bitwarden.exe","keepass.exe",
        "keepassxc.exe","credentialuibroker.exe","lockapp.exe"],max_length=100)
    days: int = Field(default=0,ge=0,le=3650)


class Startup(BaseModel):
    capture: bool = False
    ocr: bool = False


class Scope(BaseModel):
    scope: Literal["one","range","all","selection"]
    keys: list[UUID] = Field(default_factory=list,max_length=512)
    key: UUID | None = None
    start: int | None = None
    end: int | None = None


class Controller:
    def __init__(self,root,reopen,quit_app):
        self.archive = Archive(root.parent/(root.name+"-screens"))
        self.processor = Processor(self.archive)
        self.archive.on_remove = self.processor.sync
        self.settings = Preferences(**self.archive.settings())
        self.startup = Startup(**self.archive.settings(2))
        self.startup_warning = ""
        self.enabled = False
        self.until = 0
        self.epoch = 0
        self.memory_access = False
        self.memory_generation = 0
        self.scoring = False
        self.snapshot_warning = ""
        self.snapshot_lock = threading.Lock()
        self.archive_open = False
        self.viewers = set()
        self.expire_at = 0
        self.preview = None
        self.guard = threading.RLock()
        self.taking = threading.Lock()
        self.reopen = reopen
        self.quit_app = quit_app
        self.leases = []
        self.next_slot = None
        self.alerts = {}
        self.failures = {}
        self.connected = set()
        self.focus = None
        self.idle = None
        self.tray = windows.Tray(self)
        threading.Thread(target=self.monitor_health,daemon=True,name="display-health").start()
        threading.Thread(target=self.collect,daemon=True,name="screen-collector").start()

    @property
    def viewing(self):
        return self.archive_open or bool(self.viewers)

    def schedule(self):
        if not self.leases or self.until>=253402300799:
            return None
        slot=max(self.next_slot, int(self.until+299.999)//300*300)
        for t in range(slot,slot+90000,300):
            if self.in_hours(t):
                return t
        return None

    def warning(self,key,text):
        if text:
            if self.alerts.get(key)!=text:
                self.alerts[key]=text
                self.tray.alert(text)
        else:
            self.alerts.pop(key,None)

    def monitor_health(self):
        while True:
            try:
                connected = {m["id"] for m in windows.monitors()}
                with self.guard:
                    self.connected = connected
                    self.focus = windows.focused_display()
                    self.idle = windows.idle_seconds()
                    self.warning("monitor",None)
                    for d in self.settings.displays:
                        self.warning("offline"+d,
                            d+" disconnected. Capture resumes on reconnection."
                            if self.enabled and d not in connected else None)
                    self.warning("processing","Local processing failed repeatedly. Check OCR languages and Ollama in Jobs."
                                 if self.processor.active and self.processor.failures>=3 else None)
                    self.warning("storage",self.processor.message if not self.processor.active and
                                 self.processor.message else None)
                    self.warning("notes","Daily notes failed to sync. Check Screen context."
                                 if self.processor.dirty else None)
                    self.warning("slow","Screen processing is taking longer than expected."
                                 if self.processor.status()["elapsed"]>180 else None)
            except Exception:
                with self.guard:
                    self.warning("monitor","Unable to check monitor availability.")
            time.sleep(5)

    def capture_result(self,display,failure):
        with self.guard:
            n = self.failures.get(display,0)+1 if failure else 0
            self.failures[display]=n
            self.warning("capture"+display,display+" missed three or more captures. Check Jobs."
                         if n>=3 else None)

    def jobs(self):
        with self.guard:
            monitors = [dict(display=d,selected=d in self.settings.displays,connected=d in self.connected,
                             focused=d==self.focus,failures=self.failures.get(d,0),
                             **self.archive.monitor_status(d))
                        for d in sorted(self.connected.union(self.settings.displays))]
            return dict(self.archive.jobs(),monitors=monitors,idle=self.idle,
                        threshold=self.settings.idle_minutes,alerts=list(self.alerts.values()),processing=self.processor.status(),automatic=bool(self.leases),status=self.indicator(),
                        next=self.schedule(),enabled=self.enabled)

    def collect(self):
        while True:
            time.sleep(.5)
            try:
                with self.guard:
                    if not self.leases:
                        continue
                    now=time.time()
                    if now<self.next_slot:
                        if self.next_slot-now>300:
                            self.next_slot=(int(now)//300+1)*300
                        continue
                    slot=int(now)//300*300
                    missed=(slot-self.next_slot)//300
                    first=self.next_slot
                    self.next_slot=slot+300
                    displays=self.settings.displays
                    epoch=self.epoch
                    reason=None
                    if not self.eligible(epoch):
                        reason=self.indicator()
                    elif now-slot>3:
                        reason="Late wake or clock change"
                pending = []
                for display in displays:
                    if missed:
                        self.archive.tick(first,display,f"Sleep or clock change - {missed} missed")
                    if self.archive.tick(slot,display,"Writing"):
                        pending.append(display)
                if pending:
                    failures = dict.fromkeys(pending,reason) if reason else self.capture(pending,epoch,slot)
                    if not reason:
                        for display in pending:
                            detail=failures.get(display)
                            if not detail or detail not in ("Locked or inactive desktop","Excluded application visible",
                                                             "Monitor disconnected","Capture cancelled."):
                                self.capture_result(display,detail)
                    for display,detail in failures.items():
                        self.archive.tick(slot,display,detail)
            except Exception:
                self.pause()
                with self.guard:
                    self.warning("collector","Capture paused after an error. Check disk space and resume.")

    def indicator(self):
        if not self.enabled:
            return "Capture off"
        if self.until > time.time():
            return "Capture paused"
        if not self.in_hours():
            return "Outside hours"
        return "Every 5 minutes" if self.leases else "Capture enabled"

    def notify(self):
        tray = getattr(self,"tray",None)
        if tray and tray.ready.is_set():
            try:
                tray.update()
            except Exception:
                tray.ready.clear()
                self.stop()

    def in_hours(self,stamp=None):
        if self.settings.always:
            return True
        start,end = self.settings.start,self.settings.end
        now = datetime.fromtimestamp(time.time() if stamp is None else stamp).strftime("%H:%M")
        return start <= now < end if start < end else now >= start or now < end

    def pause(self,seconds=None):
        with self.guard:
            self.epoch += 1
            self.until = time.time()+seconds if seconds else 253402300799
            self.notify()

    def stop(self):
        with self.guard:
            self.epoch += 1
            self.enabled = False
            for handle in self.leases:
                handle.Close()
            self.leases.clear()
            self.next_slot = None
            self.until = 0
            self.notify()

    def state(self):
        usage = self.archive.usage()
        if usage["low"] and self.enabled and self.until <= time.time():
            self.pause()
        with self.guard:
            return dict(settings=self.settings.model_dump(),displays=windows.monitors(),
                    startup=self.startup.model_dump(),startup_warning=self.startup_warning,
                    processing=self.processor.active,
                    storage=usage,automatic=bool(self.leases),next=self.schedule(),enabled=self.enabled,until=self.until,viewing=self.archive_open,
                    status=self.indicator(),ready=self.tray.ready.is_set())

    def eligible(self,epoch):
        return (self.enabled and self.epoch==epoch and self.tray.ready.is_set()
                and self.until <= time.time() and self.in_hours())

    def start_automatic(self):
        if not self.settings.displays:
            raise HTTPException(409,"Save at least one monitor first.")
        if not self.tray.ready.is_set() or self.archive.usage()["low"]:
            raise HTTPException(409,"Check the tray and free disk space.")
        self.acquire_displays()
        self.epoch += 1
        self.next_slot = (int(time.time())//300+1)*300
        self.enabled = True
        self.notify()

    def start_saved(self):
        with self.guard:
            warnings = []
            if self.startup.capture and not self.enabled:
                try:
                    self.start_automatic()
                except Exception:
                    warnings.append("Automatic capture could not start. Check your monitors, storage and tray.")
            if self.startup.ocr and not self.processor.active:
                try:
                    if not self.tray.ready.is_set() or self.archive.usage()["disk_low"]:
                        raise RuntimeError()
                    self.processor.control("start")
                    if not self.processor.active:
                        raise RuntimeError()
                except Exception:
                    warnings.append("Local OCR could not start. Check Screen context and storage.")
            self.startup_warning = " ".join(warnings)
            self.notify()

    def acquire_displays(self):
        handles = []
        try:
            for display in self.settings.displays:
                handle = windows.display_lease(display)
                if not handle:
                    raise HTTPException(409,"A selected monitor is already in use.")
                handles.append(handle)
        except Exception:
            for handle in handles:
                handle.Close()
            raise
        self.leases = handles

    def record_plan(self,day):
        with self.snapshot_lock:
            if not self.scoring:
                return
            try:
                accountability.snapshot(self.archive,day)
                self.snapshot_warning = ""
            except Exception:
                self.snapshot_warning = "Could not save today's plan. Historical dates may use current plans."

    def capture(self,displays,epoch,slot=None):
        if not self.taking.acquire(False):
            return dict.fromkeys(displays,"Another capture is in progress.")
        frames = []
        failures = {}
        try:
            pref = self.settings
            if self.archive.usage()["low"]:
                self.pause()
                with self.guard:
                    self.warning("collector","Capture paused. Check the image budget and free disk space.")
                return dict.fromkeys(displays,"Capture paused. Check the image budget and free disk space.")

            def inspect(display):
                if not self.eligible(epoch):
                    raise windows.CaptureSkip("Capture cancelled.")
                return windows.inspect(display,pref.blocked)

            idle = windows.idle_seconds()
            focused = windows.focused_display()
            for display in displays:
                for attempt in range(2):
                    image = None
                    try:
                        if attempt:
                            time.sleep(.12)
                        before = inspect(display)
                        if not before:
                            failures[display]="Unable to verify visible windows."
                            continue
                        if slot and not 0<=time.time()-slot<=4:
                            failures[display]="Missed capture window."
                            break
                        if not self.eligible(epoch):
                            raise windows.CaptureSkip("Capture cancelled.")
                        stamp = datetime.now().astimezone()
                        started = time.monotonic()
                        image = windows.grab(before[0])
                        after = inspect(display)
                        if not after or before[0]!=after[0] or set(before[2])!=set(after[2]):
                            failures[display]="Screen changed during both capture attempts."
                            continue
                        role = "unknown" if not focused else "active" if display==focused else "secondary"
                        activity = (role,idle,None if idle is None else int(idle>=pref.idle_minutes*60),
                                    round((time.monotonic()-started)*1000))
                        frames.append((display,before,image,stamp,activity))
                        image = None
                        failures.pop(display,None)
                        break
                    except windows.CaptureSkip as exc:
                        failures[display]=str(exc)
                        break
                    except Exception:
                        failures[display]="Unable to verify or capture this display."
                    finally:
                        if image is not None:
                            image.close()
            batch = str(slot) if slot else "manual-batch-"+secrets.token_hex(16)
            for display,before,image,stamp,activity in frames:
                # Pixels are frozen. Recheck privacy and topology at commit without
                # discarding a safe frame just because an unrelated window moved.
                def safe():
                    current = inspect(display)
                    return current and current[0]==before[0] and self.eligible(epoch)
                try:
                    self.archive.save(image,display,before[1],safe,batch,stamp,activity)
                except windows.CaptureSkip as exc:
                    failures[display]=str(exc)
                except HTTPException as exc:
                    if exc.status_code==507:
                        self.pause()
                        with self.guard:
                            self.warning("collector",exc.detail)
                    failures[display]=exc.detail
                except Exception:
                    self.pause()
                    failures[display]="Capture paused. Check storage and Windows permissions."
                    with self.guard:
                        self.warning("collector",failures[display])
            if self.scoring and any(display not in failures for display, *_ in frames):
                threading.Thread(target=self.record_plan,args=(frames[0][3].date(),),daemon=True).start()
            return failures
        finally:
            for _,_,image,_,_ in frames:
                image.close()
            self.taking.release()

    def expire(self):
        if self.settings.days and time.time() >= self.expire_at:
            self.expire_at = time.time()+3600
            with self.archive.lock:
                self.archive.remove(self.archive.scope(end=int((time.time()-86400*self.settings.days)*1000))[0])


def routes(root,reopen,quit_app,lifecycle):
    router = APIRouter(prefix="/api/desktop/screens")
    lock = threading.Lock()
    current = None

    def service():
        nonlocal current
        with lock:
            if current is None:
                try:
                    current = Controller(root,reopen,quit_app)
                except Exception:
                    raise HTTPException(503,"Cannot open the private archive. Check Windows account and disk permissions.") from None
        return current

    lifecycle["active"] = lambda: bool(current and current.enabled and current.leases)
    def tray_available():
        try:
            return service().tray.ready.wait(5)
        except HTTPException:
            return False

    def startup(index_text=False):
        if index_text:
            service().processor.configure_text("enable")
        if not tray_available():
            return False
        c = service()
        c.start_saved()
        return bool(c.archive.settings(2)) and not c.startup_warning

    lifecycle["startup"] = startup
    lifecycle["tray_available"] = tray_available
    lifecycle["tray_ready"] = lambda: bool(current and current.tray.ready.is_set())
    def shutdown():
        if current:
            current.stop()
            current.processor.control("pause")

    lifecycle["stop"] = shutdown

    @router.put("/budget")
    def budget(value: Budget):
        c = service()
        c.archive.save_settings(value.model_dump(),3)
        return c.state()

    @router.put("/startup")
    def configure_startup(preference: Startup):
        c = service()
        with c.guard:
            if preference.capture and not c.settings.displays:
                raise HTTPException(422,"Save the monitors to capture first.")
            c.archive.save_settings(preference.model_dump(),2)
            c.startup = preference
            c.startup_warning = ""
        return c.state()

    @router.post("/processing/{action}")
    def processing(action: Literal["start","pause","retry"]):
        c = service()
        c.processor.control(action)
        return c.jobs()

    @router.post("/vision")
    def vision(enabled:bool):
        c = service()
        with c.archive.lock:
            c.archive.save_settings({"vision":enabled},4)
            c.processor.generation += 1
            c.processor.vision = enabled
            c.processor.vision_warning = ""
        return {"vision":enabled}

    @router.post("/reprocess-unclear")
    def retry_unclear():
        c = service()
        with c.archive.transaction() as db:
            count = db.execute("""UPDATE processing SET state='deferred' WHERE state='done'
                AND capture IN (SELECT capture FROM observations WHERE confidence='Low')""").rowcount
            db.execute("""DELETE FROM retries WHERE capture IN (SELECT capture FROM processing
                JOIN observations USING(capture) WHERE state='deferred' AND confidence='Low')""")
            c.archive.refill(db)
        return dict(count=count,active=c.processor.active)

    @router.get("/review-labels")
    def labels():
        return screen_vision.LABELS

    @router.post("/observation/{key}")
    def review_observation(key:UUID,label:str):
        c = service()
        if label!="confirm" and label not in screen_vision.LABELS:
            raise HTTPException(422,"Choose a review label.")
        with c.archive.lock:
            with c.archive.transaction() as db:
                row = db.execute("""SELECT date(utc/1000+offset_minutes*60,'unixepoch'),s.summary
                    FROM captures c JOIN processing p ON p.capture=c.id JOIN sessions s ON s.id=c.id
                    WHERE c.id=? AND c.state='stored' AND p.state='done'""",(key.hex,)).fetchone()
                if not row:
                    raise HTTPException(409,"Refresh after processing finishes.")
                if label!="confirm":
                    db.execute("DELETE FROM sessions WHERE id=?",(key.hex,))
                    db.execute("DELETE FROM summaries WHERE capture=?",(key.hex,))
                    db.execute("INSERT INTO sessions VALUES(?,?)",(key.hex,screen_vision.LABELS[label]))
                    db.execute("INSERT INTO summaries VALUES(?,?)",(key.hex,screen_vision.LABELS[label]))
                    db.execute("INSERT INTO evidence VALUES(?,?)",(key.hex,key.hex))
                db.execute("INSERT OR REPLACE INTO observations VALUES(?,?,?,?)",
                    (key.hex,"Reviewed","Manual","Confirmed by you" if label=="confirm" else "Corrected by you"))
                db.execute("DELETE FROM scores")
            c.processor.sync(row[0])
        return {"saved":True}

    @router.post("/reprocess/{key}")
    def reprocess(key:UUID):
        c = service()
        with c.archive.transaction() as db:
            if not db.execute("""UPDATE processing SET state='deferred'
                WHERE capture=? AND state!='running'""",(key.hex,)).rowcount:
                raise HTTPException(409,"Frame unavailable or already processing.")
            db.execute("DELETE FROM retries WHERE capture=?",(key.hex,))
            db.execute("DELETE FROM analysis_versions WHERE capture=?",(key.hex,))
            c.archive.refill(db)
        return {"active":c.processor.active}

    @router.get("/context")
    def context(day:str=""):
        c = service()
        with c.archive.lock:
            days = [r[0] for r in c.archive.db.execute("""SELECT DISTINCT
                date(utc/1000+offset_minutes*60,'unixepoch') AS day FROM captures c
                JOIN sessions s ON s.id=c.id WHERE c.state='stored' ORDER BY day DESC""")]
            selected = day or (days[0] if days else "")
            return dict(days=days,groups=grouped(c.archive.db,selected)[::-1],
                        folder=str(c.archive.root/"screen-context"))

    @router.post("/context-folder")
    def context_folder():
        import os
        from syfu.screen_archive import private_directory
        c = service()
        with c.archive.lock:
            folder = c.archive.root/"screen-context"
            private_directory(folder)
            os.startfile(folder)
        return {"opened":True}


    @router.get("/jobs")
    def jobs():
        return service().jobs()

    def housekeeping():
        # Retention may run without a capture session. Never start one on boot.
        while True:
            time.sleep(30)
            try:
                if current:
                    current.expire()
                    current.notify()
                elif (root.parent/(root.name+"-screens")/"catalog.enc").exists():
                    service().expire()
            except Exception:
                if current:
                    current.stop()
    threading.Thread(target=housekeeping,daemon=True).start()

    @router.get("/indicator")
    def indicator():
        if not current:
            return {"enabled":False,"status":"Capture off"}
        status = current.indicator()
        if current.processor.active:
            status += " / Local OCR on"
        if current.alerts:
            status += " / Check Jobs"
        if current.startup_warning:
            status += " / Check startup settings"
        return {"enabled":bool(current.enabled or current.processor.active or current.startup_warning or current.alerts),
                "status":status}

    @router.get("")
    def status():
        return service().state()

    @router.put("")
    def save(pref: Preferences):
        c = service()
        import re
        pref.displays = list(dict.fromkeys(pref.displays))
        if not pref.displays or not set(pref.displays).issubset(m["id"] for m in windows.monitors()):
            raise HTTPException(422,"Select connected monitors and remove unavailable displays.")
        if not pref.always and pref.start==pref.end:
            raise HTTPException(422,"Choose different hours or turn on Capture always.")
        pref.blocked = sorted(set(app.strip().lower() for app in pref.blocked if app.strip()))
        if any(not re.fullmatch(r"[\w .()+-]{1,120}\.exe",app) for app in pref.blocked):
            raise HTTPException(422,"Use executable names such as firefox.exe.")
        with c.guard:
            c.stop()
            c.archive.save_settings(pref.model_dump())
            for d in set(c.settings.displays)-set(pref.displays):
                c.warning("offline"+d,None)
                c.warning("capture"+d,None)
                c.failures.pop(d,None)
            c.settings = pref
            c.expire_at = 0
            c.expire()
        return c.state()

    @router.post("/control/{action}")
    def control(action: Literal["auto","start","pause","resume","stop","view","close","capture"],
                until: int | None = None):
        c = service()
        if action == "capture":
            with c.guard:
                displays,epoch = c.settings.displays,c.epoch
            failures = c.capture(displays,epoch)
            return dict(c.state(),saved=len(displays)-len(failures),skipped=failures)
        with c.guard:
            if action in ("auto","start","resume"):
                if c.enabled and action!="resume":
                    raise HTTPException(409,"Stop the current session first.")
                if action=="resume" and not c.enabled:
                    raise HTTPException(409,"Start a new session first.")
                if not c.tray.ready.is_set() or c.archive.usage()["low"]:
                    raise HTTPException(409,"Check storage, tray and shortcut availability.")
                if not set(c.settings.displays).intersection(m["id"] for m in windows.monitors()):
                    raise HTTPException(409,"Connect a selected monitor or save a different selection.")
                if action=="auto":
                    c.start_automatic()
                else:
                    c.epoch += 1
                    if c.leases:
                        c.next_slot=(int(time.time())//300+1)*300
                    c.enabled = True
                c.until = 0
                c.warning("collector",None)
            elif action=="pause":
                if until is not None and not time.time()<until<253402300799:
                    raise HTTPException(422,"Choose a future time.")
                c.pause(until-time.time() if until else None)
            elif action=="stop":
                c.stop()
            else:
                c.archive_open = action=="view"
            c.notify()
        return c.state()

    @router.get("/insights/access")
    def memory_access():
        return dict(enabled=service().memory_access)

    @router.post("/insights/access")
    def set_memory_access(enabled:bool):
        c = service()
        with c.guard:
            c.memory_generation += 1
            c.memory_access = enabled
        return dict(enabled=enabled)

    @router.post("/insights")
    def insights(request:activity_memory.Request,response:Response):
        c = service()
        generation = c.memory_generation
        def allowed():
            return c.memory_access and generation==c.memory_generation
        if not allowed():
            raise HTTPException(403,"Enable local activity memory first.")
        response.headers["Cache-Control"] = "no-store"
        return activity_memory.consolidate(c.archive,request,allowed)

    @router.get("/behavior")
    def behavior_report(day:date,minimum:int=25):
        if not 1900<=day.year<=9998 or minimum not in (25,45,60):
            raise HTTPException(422,"Choose a supported date and focus threshold.")
        return behavior.report(service().archive,day,minimum)

    @router.get("/accountability")
    def scorecard(day:date,week:bool=False):
        c = service()
        if not 1900<=day.year<=9998:
            raise HTTPException(422,"Choose a date between 1900 and 9998.")
        return dict(accountability.report(c.archive,day,week,c.scoring),snapshotWarning=c.snapshot_warning)

    @router.post("/accountability/scoring")
    def scoring(enabled:bool):
        c = service()
        c.scoring = enabled
        if enabled:
            c.record_plan(date.today())
        return {"enabled":enabled}

    @router.post("/accountability/review")
    def review(edit:accountability.Correction):
        accountability.correct(service().archive,edit)
        return {"saved":True}

    @router.post("/timeline/{viewer}/open")
    def open_timeline(viewer:UUID):
        c = service()
        with c.guard:
            c.viewers.add(viewer)
            return {"opened":True}

    @router.post("/timeline/{viewer}/close")
    def close_timeline(viewer:UUID):
        c = service()
        with c.guard:
            c.viewers.discard(viewer)
            return {"closed":True}

    @router.post("/timeline/{viewer}")
    def browse(viewer:UUID,filters:Filters):
        c = service()
        if viewer not in c.viewers:
            raise HTTPException(409,"Reopen the timeline to browse screenshots.")
        return timeline(c.archive,filters)

    @router.post("/timeline/{viewer}/mark/{key}")
    def mark(viewer:UUID,key:UUID,edit:FrameMark):
        c = service()
        if viewer not in c.viewers:
            raise HTTPException(409,"Open the timeline first.")
        with c.archive.transaction() as db:
            if not db.execute("SELECT 1 FROM captures WHERE id=? AND state='stored'",(key.hex,)).fetchone():
                raise HTTPException(404,"Capture unavailable.")
            if edit.starred or edit.note.strip():
                db.execute("INSERT OR REPLACE INTO frame_marks VALUES(?,?,?)",
                           (key.hex,edit.starred,edit.note.strip()))
            else:
                db.execute("DELETE FROM frame_marks WHERE capture=?",(key.hex,))
        return {"saved":True}

    @router.post("/timeline/{viewer}/text/{action}")
    def text_search(viewer:UUID,action:Literal["enable","disable","backfill"]):
        c = service()
        if viewer not in c.viewers:
            raise HTTPException(409,"Open the timeline first.")
        c.processor.configure_text(action)
        return {"active":c.processor.active}

    @router.get("/timeline/{viewer}/details/{key}")
    def frame_details(viewer:UUID,key:UUID,response:Response):
        c = service()
        if viewer not in c.viewers:
            raise HTTPException(409,"Open the timeline first.")
        response.headers["Cache-Control"] = "private, no-store"
        with c.archive.lock:
            row = c.archive.db.execute("""SELECT s.summary,o.confidence,o.reason,o.source,
                p.state AS processing,t.body,q.failed FROM captures c
                LEFT JOIN sessions s ON s.id=c.id
                LEFT JOIN observations o ON o.capture=c.id
                LEFT JOIN processing p ON p.capture=c.id
                LEFT JOIN frame_text t ON t.capture=c.id
                LEFT JOIN text_queue q ON q.capture=c.id
                WHERE c.id=? AND c.state='stored'""",(key.hex,)).fetchone()
            if not row:
                raise HTTPException(404,"Screenshot unavailable.")
            result = dict(row)
            enabled = bool(c.archive.settings(5).get("enabled"))
            if not enabled:
                result["body"] = None
            return dict(result,enabled=enabled,active=c.processor.active)

    @router.get("/timeline/{viewer}/sessions")
    def sessions_day(viewer:UUID,day:date|None=None):
        c = service()
        if viewer not in c.viewers:
            raise HTTPException(409,"Open the timeline before browsing.")
        with c.archive.lock:
            days = [r[0] for r in c.archive.db.execute("""SELECT DISTINCT
                date(utc/1000+offset_minutes*60,'unixepoch') AS d FROM captures
                WHERE state='stored' AND slot NOT LIKE 'manual-%' ORDER BY d DESC""")]
        selected = day or (date.fromisoformat(days[0]) if days else date.today())
        if not 1900<=selected.year<=9998:
            raise HTTPException(422,"Choose a date between 1900 and 9998.")
        report = accountability.report(c.archive,selected,False,c.scoring,include_sessions=True)
        return dict(day=selected,days=days,sessions=report["days"][0]["sessions"])

    @router.get("/timeline/{viewer}/filmstrip")
    def filmstrip_day(viewer:UUID,day:date|None=None):
        c = service()
        if viewer not in c.viewers:
            raise HTTPException(409,"Open the timeline before browsing.")
        return filmstrip(c.archive,day)

    @router.get("/archive")
    def archive(offset:int=0):
        return service().archive.entries(offset=max(0,offset))

    @router.get("/image/{key}")
    def image(key:UUID,thumb:bool=False):
        c = service()
        if not c.viewing:
            raise HTTPException(409,"Open the archive first.")
        data = c.archive.image(key.hex,thumb)
        return Response(data,media_type="image/webp" if data.startswith(b"RIFF") else "image/png",
                        headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})

    def selection(a,scope):
        if scope.scope=="selection" and scope.keys:
            import hashlib
            keys = sorted({key.hex for key in scope.keys})
            if any(not a.db.execute("SELECT 1 FROM captures WHERE id=?",(key,)).fetchone() for key in keys):
                raise HTTPException(409,"Selection changed. Refresh the timeline.")
            return keys,hashlib.sha256("".join(keys).encode()).hexdigest()
        if scope.scope=="all":
            return a.scope()
        if scope.scope=="one" and scope.key:
            return a.scope(key=scope.key.hex)
        if scope.scope=="range" and scope.start and scope.end and 0<scope.start<scope.end<2**63:
            return a.scope(start=scope.start,end=scope.end)
        raise HTTPException(422,"Choose a valid time range or capture.")

    @router.post("/delete-preview")
    def preview(scope:Scope):
        c = service()
        with c.archive.lock:
            ids,digest = selection(c.archive,scope)
            token = secrets.token_urlsafe()
            c.preview = (token,scope,digest,time.monotonic()+90)
            return {"token":token,"count":len(ids)}

    @router.post("/delete")
    def remove(token:str):
        c = service()
        with c.archive.lock:
            prev,c.preview = c.preview,None
            if not prev or prev[0]!=token or prev[3]<time.monotonic():
                raise HTTPException(409,"Preview this deletion again.")
            ids,digest = selection(c.archive,prev[1])
            if digest != prev[2]:
                raise HTTPException(409,"Archive changed. Preview this deletion again.")
            c.archive.remove(ids)
        return {"removed":len(ids)}
    return router
