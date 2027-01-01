"""Event outcomes shared by both processors. No activity payloads are retained."""
import sqlite3
from contextlib import closing, contextmanager
from background.utils.log import repaired, IGNORE_TOOLS
from background.protection import version


def initialize(con):
    con.execute("""CREATE TABLE IF NOT EXISTS outcomes(
        lane TEXT, event TEXT, source TEXT, status TEXT, draft TEXT,
        PRIMARY KEY(lane,event))""")
    con.execute("CREATE INDEX IF NOT EXISTS outcomes_status ON outcomes(lane,status)")


def batch(con, lane, records, repair=True):
    if repair:
        sources = [r[0] for r in con.execute(
            "SELECT source FROM outcomes WHERE lane=? AND status IN ('invalid','pending','tail')", (lane,))]
        if len(records) < 5:
            from itertools import islice
            seen = {r.get("_source") for r in records}
            records = [*records, *islice((r for r in repaired(sources) if r["_source"] not in seen), 5-len(records))]
    pending = {}
    for row in records:
        source = row.get("_source") or version(row)
        if row.get("_tail"):
            con.execute("INSERT OR IGNORE INTO outcomes VALUES(?,?,?,'tail',NULL)",
                        (lane,"bad:"+source,source))
            continue
        if row.get("_invalid"):
            con.execute("INSERT OR IGNORE INTO outcomes VALUES(?,?,?,'invalid',NULL)",
                        (lane, "bad:"+source, source))
            continue
        con.execute("DELETE FROM outcomes WHERE lane=? AND event=?", (lane, "bad:"+source))
        event = "id:"+row["log_id"] if "log_id" in row else "line:"+source+":"+version(row)
        con.execute("INSERT OR IGNORE INTO outcomes VALUES(?,?,?,'pending',NULL)", (lane,event,source))
        status, origin = con.execute("SELECT status,source FROM outcomes WHERE lane=? AND event=?",
                                    (lane,event)).fetchone()
        if origin != source:
            con.execute("INSERT OR IGNORE INTO outcomes VALUES(?,?,?,'duplicate',NULL)",
                        (lane,"duplicate:"+source,source))
        elif status == "pending":
            if row["tool_name"] in IGNORE_TOOLS:
                finish(con,lane,event,"excluded")
            else:
                pending[event] = row
    return pending


def finish(con, lane, event, status, draft=None):
    con.execute("UPDATE outcomes SET status=?,draft=? WHERE lane=? AND event=?",
                (status,draft,lane,event))


@contextmanager
def ownership(root):
    # A separate SQLite connection owns the AI run across await. OS locks vanish
    # on process death. No open ledger transaction during network I/O.
    path = root / ".preview-owner.db"
    if path.is_symlink() or path.resolve() != root.resolve()/path.name:
        raise ValueError("Invalid ownership file")
    with closing(sqlite3.connect(path, timeout=0)) as con:
        try:
            con.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                raise
            yield False
        else:
            yield True
