"""US10 server worker. Each DB transaction ends before any matching operation."""
import argparse
import os
from pathlib import Path
import sys
import time

import psycopg
from psycopg.types.json import Jsonb

# A source checkout has sibling worker/ and backend/ directories. The lab
# image puts the same server modules next to this script under /app.
HERE = Path(__file__).resolve().parent
if HERE.name == "worker":
    sys.path.insert(0, str(HERE.parent / "backend"))
import matching_engine
from matching_text import object_description


def sandbox_config():
    if os.getenv("LL_LAB") != "isolated-demo" or os.getenv("SUPABASE_URL"):
        raise SystemExit("Restricted to the isolated lab without Supabase")
    native = os.getenv("LL_LAB_NATIVE") == "yes"
    return dict(dbname="lostlink_e1_sandbox", user="lab_runner", connect_timeout=3,
                host="127.0.0.1" if native else "database", port=55438 if native else 5432)


def claim(db):
    return db.execute("select lostlink_private.claim_job()").fetchone()[0]


def finish(db, job, outcome, pairs=()):
    return db.execute("select lostlink_private.finish_job(%s,%s,%s,%s,%s)",
                      (job["id"], job["v"], job["lease"], outcome, Jsonb(pairs))).fetchone()[0]


def compare(job, engine):
    """Only local pair_key sees IDs. compare_text filters and re-labels the batch."""
    candidates = job["candidates"]
    if candidates and engine is matching_engine:
        # One text outside J03's vocabulary must not poison a whole mixed
        # batch or be stored as a negative. J07 rejects a wholly unreadable
        # batch. A genuinely empty queue selection still succeeds below.
        usable = [r for r in candidates if object_description({"description": r["text"]})]
        if not usable:
            raise ValueError("no_candidate_text")
        if len(usable) != len(candidates):
            print("skipped_unusable_text", len(candidates) - len(usable), flush=True)
        candidates = usable
    choices = {f"c{i}": row for i, row in enumerate(candidates)}
    if not choices:
        return []
    keys = []
    for item in choices.values():
        a, b = (job, item) if job["kind"] == "lost" else (item, job)
        key = (a["id"], a["v"], b["id"], b["v"])
        if engine.pair_key(*key) != key:
            raise ValueError("Unexpected pair contract")
        keys.append(key)
    if len(set(keys)) != len(keys):
        raise ValueError("Duplicate candidate")
    text = {label: row["text"] for label, row in choices.items()}
    hits = engine.compare_text(job["text"], text)
    if (not isinstance(hits, list) or any(type(x) is not str or x not in choices for x in hits)
            or len(set(hits)) != len(hits)):
        raise ValueError("Invalid selection")
    return [{"id": row["id"], "v": row["v"], "hit": label in hits}
            for label, row in choices.items()]


def cycle(db, engine):
    job = claim(db)
    if job is None:
        return "idle"
    try:
        pairs = compare(job, engine)
    except (TimeoutError, ConnectionError):
        return finish(db, job, "retry")
    except Exception:
        # A broken contract, bad input or definitive rejection is never a valid empty response.
        return finish(db, job, "failed")
    return finish(db, job, "ok", pairs)


def server_engine():
    """Reject missing configuration before taking a lease. Never fall back."""
    if os.getenv("LL_MATCH_MODULE", "matching_engine") != "matching_engine":
        sys.exit("LL_MATCH_MODULE must be matching_engine")
    key = os.getenv("GEMINI_API_KEY")
    if not key or not all(33 <= ord(c) <= 126 for c in key):
        sys.exit("Configure GEMINI_API_KEY on the worker server")
    return matching_engine


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--lab", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="Allow calls to Gemini in the isolated lab")
    mode.add_argument("--simulate", action="store_true", help="Old offline regression fixture, lab only")
    args = parser.parse_args(argv)
    if args.lab:
        config = sandbox_config()
        if args.simulate:
            if HERE.name == "worker":
                sys.path.insert(0, str(HERE.parent / "lab"))
            import simulated_engine as engine
            print("LAB_SIMULATION", flush=True)
        elif args.live:
            engine = server_engine()
            print("LAB_MATCHING_ENGINE_GEMINI", flush=True)
        else:
            parser.error("--lab requires --live or --simulate")
    else:
        if args.live or args.simulate:
            parser.error("--live and --simulate require --lab")
        if not os.getenv("LL_WORKER_DSN"):
            sys.exit("Configure LL_WORKER_DSN on the worker server")
        engine = server_engine()
        config = {"conninfo": os.environ["LL_WORKER_DSN"], "connect_timeout": 4}
    while True:
        try:
            with psycopg.connect(**config, autocommit=True) as db:
                while True:
                    outcome = cycle(db, engine)
                    if args.once or outcome != "idle":
                        print(outcome, flush=True)
                    if args.once:
                        return
                    if outcome == "idle":
                        time.sleep(1)
        except psycopg.Error:
            # Never log the DSN, SQL parameters, report text or provider exception.
            if args.once:
                sys.exit("Database unavailable")
            print("database_retry", flush=True)
            time.sleep(5)


if __name__ == "__main__":
    main()
