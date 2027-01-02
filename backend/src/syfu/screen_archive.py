"""Windows-only private screen archive. SQLite stays in RAM, persisted as sealed snapshots."""
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from uuid import uuid4

import win32api
import win32con
import win32crypt
import win32security as security
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import HTTPException

RESERVE = 2 * 1024**3
SCHEMA = """
CREATE TABLE IF NOT EXISTS settings(id INTEGER PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS captures(
 id TEXT PRIMARY KEY, utc INTEGER NOT NULL, offset_minutes INTEGER NOT NULL,
 display TEXT NOT NULL, app TEXT NOT NULL, state TEXT NOT NULL, digest TEXT NOT NULL,
 version INTEGER NOT NULL, slot TEXT NOT NULL, UNIQUE(slot,display));
CREATE TABLE IF NOT EXISTS capture_info(
 capture TEXT PRIMARY KEY REFERENCES captures(id) ON DELETE CASCADE,
 role TEXT, idle_seconds INTEGER, idle INTEGER, capture_ms INTEGER,
 processed INTEGER, processing_ms INTEGER);
CREATE INDEX IF NOT EXISTS capture_display_time ON captures(display,utc);
CREATE TABLE IF NOT EXISTS processing(
 capture TEXT PRIMARY KEY REFERENCES captures(id) ON DELETE CASCADE, state TEXT);
CREATE INDEX IF NOT EXISTS processing_state ON processing(state);
CREATE INDEX IF NOT EXISTS capture_day ON captures(date(utc/1000+offset_minutes*60,'unixepoch'),utc);
CREATE INDEX IF NOT EXISTS capture_time ON captures(utc,id);
CREATE INDEX IF NOT EXISTS capture_app ON captures(app,utc);
CREATE INDEX IF NOT EXISTS capture_hash ON captures(digest,display);
CREATE TABLE IF NOT EXISTS media(
 capture TEXT PRIMARY KEY REFERENCES captures(id) ON DELETE CASCADE,
 blob TEXT NOT NULL, bytes INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS media_blob ON media(blob);
CREATE TABLE IF NOT EXISTS ticks(slot INTEGER, display TEXT, result TEXT, PRIMARY KEY(slot,display));
CREATE TABLE IF NOT EXISTS retries(capture TEXT PRIMARY KEY REFERENCES processing(capture) ON DELETE CASCADE,
 attempts INTEGER, due REAL, token TEXT);
CREATE TABLE IF NOT EXISTS observations(
 capture TEXT PRIMARY KEY REFERENCES captures(id) ON DELETE CASCADE,
 confidence TEXT NOT NULL, source TEXT NOT NULL, reason TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS observation_quality ON observations(confidence);
CREATE TABLE IF NOT EXISTS analysis_versions(
 capture TEXT PRIMARY KEY REFERENCES captures(id) ON DELETE CASCADE, version INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, summary TEXT);
CREATE TABLE IF NOT EXISTS evidence(
 capture TEXT REFERENCES captures(id) ON DELETE CASCADE,
 session TEXT REFERENCES sessions(id) ON DELETE CASCADE, PRIMARY KEY(capture,session));
CREATE TABLE IF NOT EXISTS alignment_reviews(
 capture TEXT PRIMARY KEY REFERENCES captures(id) ON DELETE CASCADE,
 decision TEXT NOT NULL,target TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS frame_marks(
 capture TEXT PRIMARY KEY REFERENCES captures(id) ON DELETE CASCADE,
 starred INTEGER NOT NULL,note TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS frame_text(
 capture TEXT PRIMARY KEY REFERENCES captures(id) ON DELETE CASCADE,
 body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS text_queue(
 capture TEXT PRIMARY KEY REFERENCES captures(id) ON DELETE CASCADE,
 failed INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS day_plans(day TEXT PRIMARY KEY, recorded INTEGER, payload TEXT);
CREATE TRIGGER IF NOT EXISTS clear_day_plan AFTER DELETE ON captures BEGIN
 DELETE FROM day_plans WHERE day=date(old.utc/1000+old.offset_minutes*60,'unixepoch')
 AND NOT EXISTS (SELECT 1 FROM captures WHERE date(utc/1000+offset_minutes*60,'unixepoch')=day_plans.day);
END;
CREATE TABLE IF NOT EXISTS scores(period TEXT PRIMARY KEY, score REAL);
CREATE TABLE IF NOT EXISTS deletions(id TEXT PRIMARY KEY, removed INTEGER, purged INTEGER);
CREATE VIRTUAL TABLE IF NOT EXISTS summaries USING fts5(capture UNINDEXED,summary);
CREATE TRIGGER IF NOT EXISTS remove_related BEFORE DELETE ON captures BEGIN
 DELETE FROM sessions WHERE id IN (SELECT session FROM evidence WHERE capture=old.id);
 DELETE FROM summaries WHERE capture=old.id;
 DELETE FROM scores;
END;
"""


def private_directory(path):
    if path.is_symlink() or path.is_junction() or path.resolve() != path.parent.resolve()/path.name:
        raise ValueError("Invalid archive location")
    token = security.OpenProcessToken(win32api.GetCurrentProcess(),win32con.TOKEN_QUERY)
    try:
        sid = security.GetTokenInformation(token,security.TokenUser)[0]
    finally:
        token.Close()
    acl = security.ACL()
    acl.AddAccessAllowedAceEx(security.ACL_REVISION, 3, 0x1F01FF, sid)
    path.mkdir(mode=0o700,exist_ok=True)
    if security.GetFileSecurity(str(path),security.OWNER_SECURITY_INFORMATION).GetSecurityDescriptorOwner() != sid:
        raise PermissionError("Archive belongs to another account")
    security.SetNamedSecurityInfo(str(path),security.SE_FILE_OBJECT,
        security.DACL_SECURITY_INFORMATION | security.PROTECTED_DACL_SECURITY_INFORMATION,
        None,None,acl,None)


def atomic(path,data):
    with tempfile.NamedTemporaryFile(dir=path.parent,prefix="stage-",delete=False) as out:
        temp = Path(out.name)
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    try:
        os.replace(temp,path)
    finally:
        temp.unlink(missing_ok=True)


class Archive:
    def __init__(self, folder):
        self.root = folder
        self.lock = RLock()
        private_directory(folder)
        import msvcrt
        self.writer = self.path("writer.lock").open("a+b")
        self.writer.seek(0)
        msvcrt.locking(self.writer.fileno(),msvcrt.LK_NBLCK,1)
        key = self.path("archive.key")
        self.index = self.path("catalog.enc")
        if not key.exists():
            if self.index.exists() or any(folder.glob("*.frame")):
                raise ValueError("Archive key unavailable")
            atomic(key,win32crypt.CryptProtectData(secrets.token_bytes(32),"SYFU screens",None,None,None,1))
        self.cipher = AESGCM(win32crypt.CryptUnprotectData(key.read_bytes(),None,None,None,1)[1])
        self.db = sqlite3.connect(":memory:",check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.hashes = []
        if self.index.exists():
            self.reload()
        elif any(folder.glob("*.frame")):
            raise ValueError("Archive catalog unavailable")
        self.db.execute("PRAGMA temp_store=MEMORY")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA secure_delete=ON")
        self.db.executescript(SCHEMA)
        self.db.create_function("fold",1,str.casefold,deterministic=True)
        self.indexed_search = sqlite3.sqlite_version_info >= (3,43,0)
        if self.indexed_search and not self.db.execute(
                "SELECT 1 FROM sqlite_master WHERE name='screen_terms'").fetchone():
            self.db.executescript("""
                BEGIN;
                CREATE VIRTUAL TABLE screen_terms USING fts5(
                    body,tokenize='trigram',content='',contentless_delete=1);
                CREATE VIEW screen_documents AS SELECT c.rowid AS n,c.id,
                    fold(c.app||' '||c.display||' '||coalesce(s.summary,'')) AS body
                    FROM captures c LEFT JOIN sessions s ON s.id=c.id;
                INSERT INTO screen_terms(rowid,body) SELECT n,body FROM screen_documents;
                CREATE TRIGGER index_frame AFTER INSERT ON captures BEGIN
                    INSERT INTO screen_terms(rowid,body) SELECT n,body FROM screen_documents WHERE id=new.id;
                END;
                CREATE TRIGGER unindex_frame AFTER DELETE ON captures BEGIN
                    DELETE FROM screen_terms WHERE rowid=old.rowid;
                END;
                CREATE TRIGGER index_summary AFTER INSERT ON sessions BEGIN
                    INSERT OR REPLACE INTO screen_terms(rowid,body)
                        SELECT n,body FROM screen_documents WHERE id=new.id;
                END;
                CREATE TRIGGER unindex_summary AFTER DELETE ON sessions BEGIN
                    INSERT OR REPLACE INTO screen_terms(rowid,body)
                        SELECT n,body FROM screen_documents WHERE id=old.id;
                END;
                COMMIT;
            """)
        with self.db:
            self.db.execute("""INSERT OR IGNORE INTO observations
                SELECT id,CASE WHEN summary IN ('Activity unclear.','No usable text detected.')
                    OR summary LIKE '%(OCR only)' OR summary LIKE 'Visible %'
                    OR summary LIKE '% other content%' OR summary LIKE '%screen capture settings%'
                    THEN 'Low' ELSE 'Unrated' END,'Legacy','Predates confidence tracking'
                FROM sessions WHERE id IN (SELECT id FROM captures)""")
        self.persist()
        self.reconcile()
        with self.transaction() as db:
            db.execute("UPDATE ticks SET result='Interrupted' WHERE result='Writing'")
            db.execute("UPDATE processing SET state='deferred' WHERE state='waiting' AND capture NOT IN (SELECT capture FROM processing LIMIT 512)")
            self.recovered = db.execute("UPDATE processing SET state='waiting' WHERE state='running'").rowcount
            db.execute("UPDATE retries SET due=0,attempts=max(0,attempts-1),token=NULL WHERE token IS NOT NULL")
            self.refill(db)

    @staticmethod
    def refill(db):
        free = 512-db.execute("SELECT count(*) FROM processing WHERE state IN ('waiting','running')").fetchone()[0]
        if free>0:
            db.execute("""UPDATE processing SET state='waiting' WHERE capture IN
                (SELECT capture FROM processing JOIN captures ON id=capture
                 WHERE processing.state='deferred' ORDER BY utc LIMIT ?)""",(free,))

    def requeue_unclear(self):
        # Keep the previous note visible until the new result commits atomically.
        with self.transaction() as db:
            db.execute("""UPDATE processing SET state='deferred' WHERE state='done'
                       AND capture NOT IN (SELECT capture FROM observations WHERE source='Manual')
                       AND capture IN (SELECT capture FROM summaries WHERE
                       summary LIKE '%(OCR only)' OR
                       ((summary IN ('Activity unclear.','No usable text detected.') OR summary LIKE '% other content%'
                         OR summary LIKE '%screen capture settings%' OR summary LIKE 'Visible content: system settings%'
                         OR summary LIKE 'Visible references:%' OR summary LIKE '%Codex conversation%'
                         OR summary LIKE 'SYFU shows %' OR summary LIKE '%video playback%')
                        AND capture NOT IN (SELECT capture FROM analysis_versions WHERE version>=4)))""")
            db.execute("DELETE FROM retries WHERE capture IN (SELECT capture FROM processing WHERE state='deferred')")
            self.refill(db)

    def claim_work(self,now):
        # Only a processing worker may lease images. Never run inference on the collector.
        with self.lock:
            row=self.db.execute("""SELECT p.capture, coalesce(r.attempts,0) FROM processing p
                LEFT JOIN retries r USING(capture) JOIN captures c ON c.id=p.capture
                WHERE p.state IN ('waiting','running') AND coalesce(r.due,0)<=?
                ORDER BY c.utc LIMIT 1""",(now,)).fetchone()
            if not row:
                return None
            with self.transaction() as db:
                key,n=row
                if n>=4:
                    db.execute("UPDATE processing SET state='failed' WHERE capture=?",(key,))
                    self.refill(db)
                    return None
                token=uuid4().hex
                db.execute("INSERT OR REPLACE INTO retries VALUES(?,?,?,?)",(key,n+1,now+600,token))
                db.execute("UPDATE processing SET state='running' WHERE capture=?",(key,))
                return key,token

    def finish_work(self,key,token,summary,now,duration=None,quality=None,raw=None):
        with self.transaction() as db:
            row=db.execute("SELECT attempts FROM retries WHERE capture=? AND token=?",(key,token)).fetchone()
            if not row:
                return
            if raw is not None and self.settings(5).get("enabled"):
                db.execute("INSERT OR REPLACE INTO frame_text VALUES(?,?)",(key,raw))
                db.execute("DELETE FROM text_queue WHERE capture=?",(key,))
            if summary:
                db.execute("""INSERT INTO capture_info(capture,processed,processing_ms) VALUES(?,?,?)
                    ON CONFLICT(capture) DO UPDATE SET processed=excluded.processed,
                    processing_ms=excluded.processing_ms""",(key,int(now*1000),duration))
                db.execute("INSERT OR REPLACE INTO analysis_versions VALUES(?,5)",(key,))
                db.execute("INSERT OR REPLACE INTO observations VALUES(?,?,?,?)",
                           (key,*(quality or ("Unrated","OCR","No confidence estimate"))))
                db.execute("DELETE FROM summaries WHERE capture=?",(key,))
                db.execute("DELETE FROM sessions WHERE id=?",(key,))
                db.execute("DELETE FROM scores")
                db.execute("INSERT INTO summaries(capture,summary) VALUES(?,?)",(key,summary))
                db.execute("INSERT INTO sessions VALUES(?,?)",(key,summary))
                db.execute("INSERT INTO evidence VALUES(?,?)",(key,key))
            status='done' if summary else 'failed' if row[0]>=4 else 'waiting'
            db.execute("UPDATE processing SET state=? WHERE capture=?",(status,key))
            db.execute("UPDATE retries SET token=NULL,due=? WHERE capture=?",(now+60*2**(row[0]-1),key))
            self.refill(db)
            return True

    def tick(self,slot,display,result):
        with self.transaction() as db:
            db.execute("DELETE FROM ticks WHERE slot<?",(slot-30*86400,))
            if result=="Writing":
                return db.execute("INSERT OR IGNORE INTO ticks VALUES(?,?,?)",(slot,display,result)).rowcount
            db.execute("""INSERT INTO ticks VALUES(?,?,?) ON CONFLICT(slot,display)
                       DO UPDATE SET result=excluded.result WHERE ticks.result='Writing'""",(slot,display,result))

    def monitor_status(self,display):
        with self.lock:
            last = self.db.execute("""SELECT utc,role,idle,capture_ms FROM captures c
                LEFT JOIN capture_info i ON c.id=i.capture
                WHERE display=? AND state='stored' ORDER BY utc DESC LIMIT 1""",(display,)).fetchone()
            processed = self.db.execute("""SELECT processed,processing_ms FROM capture_info i
                JOIN captures c ON c.id=i.capture WHERE display=? AND processed IS NOT NULL
                ORDER BY processed DESC LIMIT 1""",(display,)).fetchone()
            return dict(**dict(last or {}),**dict(processed or {}))

    def jobs(self):
        with self.lock:
            counts=dict(self.db.execute("SELECT state,count(*) FROM processing GROUP BY state"))
            last=self.db.execute("SELECT max(utc) FROM captures WHERE state='stored'").fetchone()[0]
            gaps=[dict(r) for r in self.db.execute("SELECT slot,display,result FROM ticks WHERE result NOT IN ('Saved','Writing') ORDER BY slot DESC LIMIT 5")]
            return dict(last=last,counts=counts,gaps=gaps,recovered=self.recovered)


    def path(self,name):
        p = self.root/name
        if (self.root.is_symlink() or self.root.is_junction() or p.is_symlink() or
                p.is_junction() or p.parent != self.root or
                (p.exists() and (not p.is_file() or p.stat().st_nlink != 1))):
            raise ValueError("Invalid archive entry")
        return p

    def sealed(self,name,data):
        nonce = secrets.token_bytes(12)
        return nonce+self.cipher.encrypt(nonce,data,name.encode())

    def read(self,name):
        blob = self.path(name).read_bytes()
        return self.cipher.decrypt(blob[:12],blob[12:],name.encode())

    def reload(self):
        # Legacy catalogs are converted by atomic replacement on first persist.
        with self.index.open("rb") as src:
            paged = src.read(16)==b"SQLite format 3\x00"
        self.hashes = []
        if not paged:
            self.db.deserialize(self.read(self.index.name))
        else:
            disk = sqlite3.connect(self.index)
            try:
                data = bytearray()
                for n,blob in disk.execute("SELECT n,value FROM pages ORDER BY n"):
                    page = self.cipher.decrypt(blob[:12],blob[12:],f"catalog:{n}".encode())
                    if n==0:
                        manifest = page
                    else:
                        if n!=len(self.hashes)+1:
                            raise ValueError("Missing catalog page")
                        self.hashes.append(hashlib.sha256(page).digest())
                        data.extend(page)
                if not self.hashes or manifest!=hashlib.sha256(b"".join(self.hashes)).digest():
                    raise ValueError("Invalid catalog manifest")
                self.db.deserialize(bytes(data))
            finally:
                disk.close()
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA secure_delete=ON")

    def persist(self):
        # Only ciphertext ever enters the outer database or its rollback journal.
        data = memoryview(self.db.serialize())
        hashes = [hashlib.sha256(data[i:i+4096]).digest() for i in range(0,len(data),4096)]
        if hashes==self.hashes:
            return
        target = self.index if self.hashes else self.path("stage-"+uuid4().hex)
        disk = sqlite3.connect(target)
        try:
            with disk:
                disk.execute("CREATE TABLE IF NOT EXISTS pages(n INTEGER PRIMARY KEY,value BLOB NOT NULL)")
                for i,digest in enumerate(hashes):
                    if i>=len(self.hashes) or self.hashes[i]!=digest:
                        payload = self.sealed(f"catalog:{i+1}",bytes(data[i*4096:(i+1)*4096]))
                        disk.execute("INSERT OR REPLACE INTO pages VALUES(?,?)",(i+1,payload))
                disk.execute("DELETE FROM pages WHERE n>?",(len(hashes),))
                root = hashlib.sha256(b"".join(hashes)).digest()
                disk.execute("INSERT OR REPLACE INTO pages VALUES(0,?)",(self.sealed("catalog:0",root),))
        finally:
            disk.close()
        if target!=self.index:
            os.replace(target,self.index)
        self.hashes = hashes

    @contextmanager
    def transaction(self):
        with self.lock:
            try:
                before = self.db.total_changes
                with self.db:
                    yield self.db
                if self.db.total_changes!=before:
                    self.persist()
            except Exception:
                self.reload()
                raise

    def reconcile(self):
        with self.lock:
            links = self.db.execute("""SELECT c.id,coalesce(m.blob,c.id),m.bytes FROM captures c
                LEFT JOIN media m ON m.capture=c.id""").fetchall()
            valid = {r[1] for r in links}
            sizes = {}
            for p in self.root.iterdir():
                if p.stem in valid and p.suffix in (".frame",".thumb"):
                    sizes[p.name] = self.path(p.name).stat().st_size
                if p.name.startswith("stage-") or (
                    re.fullmatch(r"[0-9a-f]{32}\.(frame|thumb)",p.name) and p.stem not in valid
                ):
                    self.path(p.name).unlink(missing_ok=True)
            with self.transaction() as db:
                for key,blob,old in links:
                    parts = [sizes.get(blob+ext,0) for ext in (".frame",".thumb")]
                    if old!=sum(parts):
                        db.execute("INSERT OR REPLACE INTO media VALUES(?,?,?)",(key,blob,sum(parts)))
                    if not all(parts):
                        db.execute("UPDATE captures SET state='incomplete' WHERE id=?", (key,))
                        db.execute("DELETE FROM processing WHERE capture=?", (key,))
                        db.execute("DELETE FROM summaries WHERE capture=?", (key,))
                        db.execute("DELETE FROM sessions WHERE id=?", (key,))
                db.execute("UPDATE deletions SET purged=1 WHERE purged=0")

    def settings(self,section=1):
        with self.lock:
            row = self.db.execute("SELECT value FROM settings WHERE id=?",(section,)).fetchone()
            return json.loads(row[0]) if row else {}

    def save_settings(self,values,section=1):
        with self.transaction() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)",(section,json.dumps(values)))

    def usage(self):
        with self.lock:
            free = shutil.disk_usage(self.root).free
            limit = self.settings(3).get("gib",0)
            stamp = (self.db.total_changes,int(time.monotonic()//60))
            if getattr(self,"_usage_stamp",None)!=stamp:
                self._totals = self.db.execute("""
                WITH files AS (SELECT blob,max(bytes) AS size,count(*) AS refs,min(utc)/1000 AS created
                    FROM media JOIN captures ON id=capture GROUP BY blob)
                SELECT coalesce(sum(refs),0),count(*),coalesce(sum(size),0),
                    coalesce(sum(size*(refs-1)),0),
                    coalesce(sum(size) FILTER(WHERE created>unixepoch()-604800),0),
                    min(7,max(1,1+(unixepoch()-coalesce(min(created),unixepoch()))/86400))
                FROM files""").fetchone()
                self._usage_stamp = stamp
            count,unique,used,saved,recent,age = self._totals
            rate = recent/age
            budget = int(limit*1024**3)
            remaining = max(0,free-RESERVE-128*1024**2)
            if budget:
                remaining = min(remaining,max(0,budget-used))
            capped = bool(budget and used>=budget)
            return dict(free=free,used=used,reserve=RESERVE,low=remaining<=0,capped=capped,
                        disk_low=free<=RESERVE+128*1024**2,count=count,unique=unique,saved=saved,
                        gib=limit,budget=budget,growth=round(rate*30),
                        days=int(remaining/rate) if rate else None)

    def save(self,image,display,app,eligible,slot=None,captured_at=None,activity=None):
        key = uuid4().hex
        now = captured_at or datetime.now().astimezone()
        digest = hashlib.sha256(f"{image.mode}:{image.size}".encode())
        digest.update(image.tobytes())
        fingerprint = digest.hexdigest()
        with self.lock:
            existing = self.db.execute("""SELECT blob,bytes FROM captures JOIN media ON id=capture
                WHERE digest=? AND version=2 AND state='stored' LIMIT 1""",(fingerprint,)).fetchone()
        data = {}
        if not existing:
            for ext in (".frame",".thumb"):
                buf = io.BytesIO()
                if ext == ".thumb":
                    image = image.copy()
                    image.thumbnail((360,220))
                try:
                    image.save(buf,format="WEBP",lossless=True,method=2,exact=True)
                except (KeyError,ValueError,OSError):
                    buf = io.BytesIO()
                    image.save(buf,format="PNG")
                data[key+ext] = buf.getvalue()
        with self.lock:
            if existing and not self.db.execute("SELECT 1 FROM media WHERE blob=?",(existing[0],)).fetchone():
                raise HTTPException(409,"Matching image was just deleted. Retry capture.")
            added = sum(len(value)+28 for value in data.values())
            usage = self.usage()
            if usage["budget"] and usage["used"]+added>usage["budget"]:
                raise HTTPException(507,"Capture paused. Increase the image budget or free archive space.")
            if usage["low"] or usage["free"] < RESERVE+added:
                raise OSError("Disk reserve")
            try:
                with self.transaction() as db:
                    if not eligible():
                        raise HTTPException(409,"Screen conditions changed. Image discarded.")
                    db.execute("INSERT INTO captures VALUES(?,?,?,?,?,?,?,?,?)",
                        (key,int(now.timestamp()*1000),int(now.utcoffset().total_seconds()/60),
                         display,app,"stored",fingerprint,
                         2,slot or "manual-"+key))
                    db.execute("INSERT INTO media VALUES(?,?,?)",(key,*(existing or (key,added))))
                    if activity:
                        db.execute("""INSERT INTO capture_info(capture,role,idle_seconds,idle,capture_ms)
                            VALUES(?,?,?,?,?)""",(key,*activity))
                    if self.settings(5).get("enabled"):
                        db.execute("INSERT INTO text_queue(capture) VALUES(?)",(key,))
                    db.execute("INSERT INTO processing VALUES(?,'deferred')",(key,))
                    self.refill(db)
                    if slot and not slot.startswith("manual-"):
                        db.execute("UPDATE ticks SET result='Saved' WHERE slot=? AND display=?",(int(slot),display))
                    for name,value in data.items():
                        atomic(self.path(name),self.sealed(name,value))
                    if not eligible():
                        raise HTTPException(409,"Screen conditions changed. Image discarded.")
            except Exception:
                for name in data:
                    self.path(name).unlink(missing_ok=True)
                raise
        return key

    def entries(self,limit=50,offset=0):
        with self.lock:
            return [dict(r) for r in self.db.execute(
                "SELECT id,utc,display,app,state FROM captures ORDER BY utc DESC,id LIMIT ? OFFSET ?",
                (limit,offset))]

    def image(self,key,thumb):
        with self.lock:
            row = self.db.execute("SELECT blob FROM media JOIN captures ON id=capture WHERE id=? AND state='stored'",(key,)).fetchone()
            if not row:
                raise HTTPException(404,"Capture unavailable.")
            return self.read(row[0]+(".thumb" if thumb else ".frame"))

    def scope(self,key=None,start=0,end=2**63-1):
        with self.lock:
            ids = [r[0] for r in self.db.execute(
                "SELECT id FROM captures WHERE utc>=? AND utc<? AND (? IS NULL OR id=?) ORDER BY id",
                (start,end,key,key))]
            return ids,hashlib.sha256("".join(ids).encode()).hexdigest()

    def remove(self,ids):
        if not ids:
            return
        with self.lock:
            with self.transaction() as db:
                blobs = set()
                for key in ids:
                    blobs.update(r[0] for r in db.execute("SELECT blob FROM media WHERE capture=?",(key,)))
                    db.execute("INSERT OR IGNORE INTO deletions VALUES(?,?,0)",
                               (key,int(datetime.now(timezone.utc).timestamp())))
                    db.execute("DELETE FROM captures WHERE id=?",(key,))
            # A crash after the catalog commit leaves only inaccessible encrypted
            # files. Startup completes the purge before serving any images.
            for blob in blobs:
                if not self.db.execute("SELECT 1 FROM media WHERE blob=?",(blob,)).fetchone():
                    for ext in (".frame",".thumb"):
                        self.path(blob+ext).unlink(missing_ok=True)
            with self.transaction() as db:
                db.executemany("UPDATE deletions SET purged=1 WHERE id=?",((key,) for key in ids))
                self.refill(db)
            if hasattr(self,"on_remove"):
                self.on_remove()
