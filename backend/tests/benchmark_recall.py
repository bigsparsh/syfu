"""Offline retrieval benchmark. Run with backend Python from backend/."""
import os
import re
import sqlite3
import tempfile
from pathlib import Path
from statistics import median
from time import perf_counter
from contextlib import closing

CASES = [
    ("When is Neptune launching?", "ORBIT42", "Neptune", "Launch date is Friday"),
    ("Which invoices are overdue?", "ACCT19", "Invoice", "Payment outstanding"),
    ("Where is the café?", "LATTE8", "Cafe", "Visit the corner shop"),
    ("Q2", "PLAN36", "Q2", "Budget planning"),
    ("When is the Aurora deadline?", "POLAR7", "Aurora deadline", "Due Thursday"),
    ("What are the migration milestones?", "MOVE20", "Migration milestones", "Ship in waves"),
    ("orchids", "BLOOM6", "Gardening", "Soak the orchid"),
    ("telescope calibration", "OPTIC4", "Observatory", "Telescope calibration checklist"),
    ("kestrel expedition", "TRAIL3", "Field guide", "forest " * 500 + "kestrel expedition"),
    ("quasarunknown", None, "", ""),
]


def baseline(query):
    words = set(re.findall(r"\w{3,}", query.casefold())) - {
        "the", "what", "about", "and", "can", "you", "for", "that", "with", "from"
    }
    context, matches = [], []
    for doc in memory.documents():
        body = doc["body"].strip()
        if not body:
            continue
        title = doc["title"]
        if doc["id"].startswith("md-") and title in (
            "context/short-term-context.md", "context/long-term-context.md"
        ):
            context.append(body[:1200])
            continue
        tokens = set(re.findall(r"\w+", (title + " " + body).casefold()))
        score = len(words & tokens)
        if score:
            # Extract a matching passage even when a Markdown file is long.
            offset = min((body.casefold().find(word) for word in words
                          if word in body.casefold()), default=0)
            start = max(0, offset - 180)
            matches.append((score, title + "\n" + body[start:start + 950]))
            continue
        if doc["id"].startswith("auto-") and len(context) < 2:
            context.append(body[:450])
    return "\n\n".join(context + [text for _, text in sorted(
        matches, key=lambda pair: -pair[0])[:4]])[:7000]


def run(size):
    memory.STORE = memory.ROOT / f"bench-{size}.db"
    memory.initialize()
    with closing(sqlite3.connect(memory.STORE)) as con, con:
        rows = [(key,title,body+" "+key,key,"2025-01-01") for _,key,title,body in CASES if key]
        rows += [(f"auto-{i}", f"Log {i}", "Archive " + "routine planning notes " * 8 +
                  ("deadline" if i%2 else "migration"),str(i),"2026-01-01") for i in range(size-len(rows))]
        con.executemany("INSERT INTO notes VALUES (?,?,?,?,?)", rows)
    for fn in (baseline,memory.recall):
        elapsed = []
        fn("warmup")
        for _ in range(3):
            hits = 0
            for query, key, *_ in CASES:
                start = perf_counter()
                output = fn(query)
                elapsed.append((perf_counter()-start)*1000)
                hits += key in output if key else not output
        print(size,fn.__name__,hits,"of",len(CASES),"median ms",round(median(elapsed),2),
              "p95 ms",round(sorted(elapsed)[28],2))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["SYFU_HOME"] = tmp
        from syfu import memory
        for size in (100,5000):
            run(size)
