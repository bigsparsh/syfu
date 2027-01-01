"""Local full-text index. The original note or Markdown file remains authoritative."""
import re
import sqlite3
from contextlib import closing
from datetime import datetime
from urllib.parse import urlencode

from fastapi import HTTPException

STOP = set(("a an the what when how where why which who about and or can could would should "
            "you me my for that this with from to it is was are were do did does in of on at "
            "be please tell show give find remember").split())


def initialize(con):
    # Stable integer rowids allow removal and updates without scanning FTS content.
    fresh = not con.execute("SELECT 1 FROM sqlite_master WHERE name='recall_text'").fetchone()
    con.executescript("""
        CREATE TABLE IF NOT EXISTS recall_items(
            seq INTEGER PRIMARY KEY, id TEXT UNIQUE, updated TEXT, stamp TEXT);
        CREATE INDEX IF NOT EXISTS recall_files ON recall_items(id,stamp) WHERE stamp IS NOT NULL;
        CREATE TABLE IF NOT EXISTS recall_preferences(
            id TEXT PRIMARY KEY, mode TEXT NOT NULL);
        CREATE VIRTUAL TABLE IF NOT EXISTS recall_text USING fts5(
            title, body, tokenize='porter unicode61 remove_diacritics 2');
        CREATE TRIGGER IF NOT EXISTS recall_remove AFTER DELETE ON recall_items BEGIN
            DELETE FROM recall_text WHERE rowid=old.seq;
        END;
        CREATE TRIGGER IF NOT EXISTS recall_insert AFTER INSERT ON notes WHEN new.body IS NOT NULL BEGIN
            INSERT INTO recall_items(id,updated) VALUES(new.id,new.updated);
            INSERT INTO recall_text(rowid,title,body)
                SELECT seq,new.title,new.body FROM recall_items WHERE id=new.id;
        END;
        CREATE TRIGGER IF NOT EXISTS recall_delete AFTER DELETE ON notes BEGIN
            DELETE FROM recall_items WHERE id=old.id;
        END;
        CREATE TRIGGER IF NOT EXISTS recall_update AFTER UPDATE ON notes BEGIN
            DELETE FROM recall_items WHERE id=old.id;
            INSERT INTO recall_items(id,updated) SELECT new.id,new.updated WHERE new.body IS NOT NULL;
            INSERT INTO recall_text(rowid,title,body)
                SELECT seq,new.title,new.body FROM recall_items WHERE id=new.id;
        END;
    """)
    if fresh or not con.execute("SELECT 1 FROM recall_items WHERE stamp IS NULL LIMIT 1").fetchone():
        with con:
            con.execute("DELETE FROM recall_items WHERE stamp IS NULL")
            con.execute("INSERT INTO recall_items(id,updated) SELECT id,updated FROM notes WHERE body IS NOT NULL")
            con.execute("""INSERT INTO recall_text(rowid,title,body)
                SELECT i.seq,n.title,n.body FROM notes n JOIN recall_items i ON i.id=n.id""")


def refresh_files(con, files):
    known = dict(con.execute("SELECT id,stamp FROM recall_items WHERE stamp IS NOT NULL"))
    for key, name, path in files:
        try:
            stat = path.stat()
            stamp = str((stat.st_dev,stat.st_ino,stat.st_mtime_ns,stat.st_size,name))
            if known.get(key) == stamp:
                known.pop(key)
                continue
            body = path.read_bytes().decode("utf-8")
        except (OSError,UnicodeError):
            continue
        known.pop(key,None)
        if name.startswith("brain/Thoughts/"):
            con.execute("INSERT OR IGNORE INTO recall_preferences VALUES(?,'excluded')", (key,))
        con.execute("DELETE FROM recall_items WHERE id=?", (key,))
        updated = datetime.fromtimestamp(stat.st_mtime).isoformat()
        row = con.execute("INSERT INTO recall_items(id,updated,stamp) VALUES(?,?,?)", (key,updated,stamp))
        con.execute("INSERT INTO recall_text(rowid,title,body) VALUES(?,?,?)", (row.lastrowid,name,body))
    con.executemany("DELETE FROM recall_items WHERE id=?", [(key,) for key in known])


def preference(store, files, key, mode):
    with closing(sqlite3.connect(store,timeout=10)) as con, con:
        con.execute("BEGIN IMMEDIATE")
        refresh_files(con,files)
        if not con.execute("SELECT 1 FROM recall_items WHERE id=?", (key,)).fetchone():
            raise HTTPException(404,"Memory no longer exists.")
        if mode == "pinned":
            count = con.execute("""SELECT count(*) FROM recall_preferences JOIN recall_items USING(id)
                                   WHERE mode='pinned' AND id<>?""",(key,)).fetchone()[0]
            if count >= 2:
                raise HTTPException(409,"Unpin a memory first. Two notes can be included in every chat.")
        con.execute("INSERT OR REPLACE INTO recall_preferences VALUES(?,?)", (key,mode))


def search(store, files, query):
    terms = list(dict.fromkeys(t for t in re.findall(r"[^\W_]+",query.lower())
                               if t not in STOP and 1 < len(t) <= 80))[:16]
    with closing(sqlite3.connect(store,timeout=10)) as con, con:
        con.execute("BEGIN IMMEDIATE")
        refresh_files(con,files)
        rows = con.execute("""SELECT i.id,t.title,i.updated,substr(t.body,1,950),'pinned'
            FROM recall_preferences p JOIN recall_items i USING(id)
            JOIN recall_text t ON t.rowid=i.seq
            WHERE p.mode='pinned' AND trim(t.body)<>'' ORDER BY i.updated DESC LIMIT 2""").fetchall()
        if terms:
            expression = " OR ".join(f'"{term}"' for term in terms)
            rows.extend(con.execute("""SELECT i.id,recall_text.title,i.updated,
                snippet(recall_text,1,'','',' … ',60),'matched'
                FROM recall_text JOIN recall_items i ON i.seq=recall_text.rowid
                LEFT JOIN recall_preferences p ON p.id=i.id
                WHERE recall_text MATCH ? AND coalesce(p.mode,'normal')='normal'
                AND trim(recall_text.body)<>''
                ORDER BY bm25(recall_text,4,1),i.updated DESC,i.id LIMIT ?""",
                (expression, 4-len(rows))).fetchall())
    return [dict(id=key,title=title,updated=updated,passage=text[:950],reason=reason,
                 url="/dashboard/memory?"+urlencode({"id":key}))
            for key,title,updated,text,reason in rows]
