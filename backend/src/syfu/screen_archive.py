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
CREATE TABLE IF NOT EXISTS processing(
 capture TEXT PRIMARY KEY REFERENCES captures(id) ON DELETE CASCADE, state TEXT);
CREATE TABLE IF NOT EXISTS ticks(slot INTEGER, display TEXT, result TEXT, PRIMARY KEY(slot,display));
CREATE TABLE IF NOT EXISTS retries(capture TEXT PRIMARY KEY REFERENCES processing(capture) ON DELETE CASCADE,
 attempts INTEGER, due REAL, token TEXT);
CREATE TABLE IF NOT EXISTS analysis_versions(
 capture TEXT PRIMARY KEY REFERENCES captures(id) ON DELETE CASCADE, version INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, summary TEXT);
CREATE TABLE IF NOT EXISTS evidence(
 capture TEXT REFERENCES captures(id) ON DELETE CASCADE,
 session TEXT REFERENCES sessions(id) ON DELETE CASCADE, PRIMARY KEY(capture,session));
CREATE TABLE IF NOT EXISTS alignment_reviews(
 capture TEXT PRIMARY KEY REFERENCES captures(id) ON DELETE CASCADE,
 decision TEXT NOT NULL,target TEXT NOT NULL);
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
        if self.index.exists():
            self.reload()
        elif any(folder.glob("*.frame")):
            raise ValueError("Archive catalog unavailable")
        self.db.execute("PRAGMA temp_store=MEMORY")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(SCHEMA)
        self.persist()
        self.reconcile()
        with self.transaction() as db:
            db.execute("UPDATE ticks SET result='Interrupted' WHERE result='Writing'")
            db.execute("UPDATE processing SET state='deferred' WHERE state='waiting' AND capture NOT IN (SELECT capture FROM processing LIMIT 512)")
            db.execute("UPDATE processing SET state='waiting' WHERE state='running'")
            db.execute("UPDATE retries SET due=0,token=NULL WHERE token IS NOT NULL")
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
                       AND capture IN (SELECT capture FROM summaries WHERE
                       summary LIKE '%(OCR only)' OR
                       ((summary IN ('Activity unclear.','No usable text detected.') OR summary LIKE '% other content%'
                         OR summary LIKE '%screen capture settings%' OR summary LIKE 'Visible content: system settings%')
                        AND capture NOT IN (SELECT capture FROM analysis_versions WHERE version>=3)))""")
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

    def finish_work(self,key,token,summary,now):
        with self.transaction() as db:
            row=db.execute("SELECT attempts FROM retries WHERE capture=? AND token=?",(key,token)).fetchone()
            if not row:
                return
            if summary:
                db.execute("INSERT OR REPLACE INTO analysis_versions VALUES(?,3)",(key,))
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

    def jobs(self):
        with self.lock:
            counts=dict(self.db.execute("SELECT state,count(*) FROM processing GROUP BY state"))
            last=self.db.execute("SELECT max(utc) FROM captures WHERE state='stored'").fetchone()[0]
            gaps=[dict(r) for r in self.db.execute("SELECT slot,display,result FROM ticks WHERE result NOT IN ('Saved','Writing') ORDER BY slot DESC LIMIT 5")]
            return dict(last=last,counts=counts,gaps=gaps)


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
        self.db.deserialize(self.read(self.index.name))
        self.db.execute("PRAGMA foreign_keys=ON")

    def persist(self):
        atomic(self.index,self.sealed(self.index.name,self.db.serialize()))

    @contextmanager
    def transaction(self):
        with self.lock:
            try:
                with self.db:
                    yield self.db
                self.persist()
            except Exception:
                self.reload()
                raise

    def reconcile(self):
        with self.lock:
            valid = {r[0] for r in self.db.execute("SELECT id FROM captures")}
            for p in self.root.iterdir():
                if p.name.startswith("stage-") or (
                    re.fullmatch(r"[0-9a-f]{32}\.(frame|thumb)",p.name) and p.stem not in valid
                ):
                    self.path(p.name).unlink(missing_ok=True)
            with self.transaction() as db:
                for key in valid:
                    if not all(self.path(key+ext).exists() for ext in (".frame",".thumb")):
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
            used = sum(p.stat().st_size for p in self.root.iterdir() if p.is_file())
            return dict(free=free,used=used,reserve=RESERVE,low=free<RESERVE+128*1024**2,
                        count=self.db.execute("SELECT count(*) FROM captures").fetchone()[0])

    def save(self,image,display,app,eligible,slot=None,captured_at=None):
        key = uuid4().hex
        now = captured_at or datetime.now().astimezone()
        data = {}
        for ext in (".frame",".thumb"):
            buf = io.BytesIO()
            if ext == ".thumb":
                image = image.copy()
                image.thumbnail((360,220))
            image.save(buf,format="PNG")
            data[key+ext] = buf.getvalue()
        with self.lock:
            if self.usage()["low"] or shutil.disk_usage(self.root).free < RESERVE+sum(map(len,data.values())):
                raise OSError("Disk reserve")
            try:
                with self.transaction() as db:
                    if not eligible():
                        raise HTTPException(409,"Screen conditions changed. Image discarded.")
                    db.execute("INSERT INTO captures VALUES(?,?,?,?,?,?,?,?,?)",
                        (key,int(now.timestamp()*1000),int(now.utcoffset().total_seconds()/60),
                         display,app,"stored",hashlib.sha256(data[key+".frame"]).hexdigest(),
                         1,slot or "manual-"+key))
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
            if not self.db.execute("SELECT 1 FROM captures WHERE id=? AND state='stored'",(key,)).fetchone():
                raise HTTPException(404,"Capture unavailable.")
            return self.read(key+(".thumb" if thumb else ".frame"))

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
                for key in ids:
                    db.execute("INSERT OR IGNORE INTO deletions VALUES(?,?,0)",
                               (key,int(datetime.now(timezone.utc).timestamp())))
                    db.execute("DELETE FROM captures WHERE id=?",(key,))
            # A crash after the catalog commit leaves only inaccessible encrypted
            # files. Startup completes the purge before serving any images.
            self.reconcile()
            with self.transaction() as db:
                self.refill(db)
            if hasattr(self,"on_remove"):
                self.on_remove()
