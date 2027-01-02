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
from syfu import accountability
from syfu.screen_timeline import Filters, timeline, filmstrip
from syfu.screen_context import Processor, grouped


class Preferences(BaseModel):
    displays: list[str] = Field(default_factory=list,max_length=64)
    always: bool = False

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
        self.scoring = False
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
        self.tray = windows.Tray(self)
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

    def jobs(self):
        with self.guard:
            return dict(self.archive.jobs(),processing=self.processor.status(),automatic=bool(self.leases),status=self.indicator(),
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
                    for display,detail in failures.items():
                        self.archive.tick(slot,display,detail)
            except Exception:
                self.pause()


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
                    if not self.tray.ready.is_set() or self.archive.usage()["low"]:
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

    def capture(self,displays,epoch,slot=None):
        if not self.taking.acquire(False):
            return dict.fromkeys(displays,"Another capture is in progress.")
        frames = []
        failures = {}
        try:
            pref = self.settings
            if self.archive.usage()["low"]:
                self.pause()
                return dict.fromkeys(displays,"Capture paused to protect free disk space.")

            def inspect(display):
                return windows.inspect(display,pref.blocked) if self.eligible(epoch) else None

            # Grab each eligible display before spending time encoding PNGs.
            for display in displays:
                try:
                    before = inspect(display)
                    if not before:
                        failures[display]="Unavailable, locked, excluded or outside capture hours."
                        continue
                    if not self.eligible(epoch) or (slot and not 0<=time.time()-slot<=4):
                        failures[display]="Cancelled or missed capture window."
                        continue
                    stamp = datetime.now().astimezone()
                    image = windows.grab(before[0])
                    frames.append((display,before,image,stamp))
                    if inspect(display)!=before:
                        failures[display]="Screen changed during capture."
                except Exception:
                    failures[display]="Unable to verify or capture this display."
            batch = str(slot) if slot else "manual-batch-"+secrets.token_hex(16)
            for display,before,image,stamp in frames:
                if display in failures:
                    continue
                try:
                    self.archive.save(image,display,before[1],
                        lambda:inspect(display)==before,batch,stamp)
                except HTTPException as exc:
                    failures[display]=exc.detail
                except Exception:
                    self.pause()
                    failures[display]="Capture paused. Check storage and Windows permissions."
            return failures
        finally:
            for _,_,image,_ in frames:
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

    def startup():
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
            groups = grouped(c.archive.db)
            days = sorted({g["day"] for g in groups},reverse=True)
            selected = day or (days[0] if days else "")
            return dict(days=days,groups=[g for g in reversed(groups) if g["day"]==selected],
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
        if current.startup_warning:
            status += " / Check startup settings"
        return {"enabled":bool(current.enabled or current.processor.active or current.startup_warning),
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

    @router.get("/accountability")
    def scorecard(day:date,week:bool=False):
        c = service()
        if not 1900<=day.year<=9998:
            raise HTTPException(422,"Choose a date between 1900 and 9998.")
        return accountability.report(c.archive,day,week,c.scoring)

    @router.post("/accountability/scoring")
    def scoring(enabled:bool):
        c = service()
        c.scoring = enabled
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
        return Response(c.archive.image(key.hex,thumb),media_type="image/png",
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
