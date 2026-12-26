"""US10 server worker. Each DB transaction ends before any matching operation."""
import argparse
import importlib
import os
import sys
import time

import psycopg
from psycopg.types.json import Jsonb


def sandbox_config():
    if os.getenv("LL_LAB") != "isolated-demo" or os.getenv("SUPABASE_URL"):
        raise SystemExit("Simulation is restricted to the isolated lab")
    native = os.getenv("LL_LAB_NATIVE") == "yes"
    return dict(dbname="lostlink_e1_sandbox", user="lab_runner", connect_timeout=3,
                host="127.0.0.1" if native else "database", port=55438 if native else 5432)


def claim(db):
    return db.execute("select lostlink_private.claim_job()").fetchone()[0]


def finish(db, job, outcome, pairs=()):
    return db.execute("select lostlink_private.finish_job(%s,%s,%s,%s,%s)",
                      (job["id"], job["v"], job["lease"], outcome, Jsonb(pairs))).fetchone()[0]


def compare(job, engine):
    """Proposed in-process adapter. The text function receives only ephemeral labels and text.
    Provider filtering and bounded I/O are the responsibility of the approved US08 adapter.
    IDs are restricted to the separate local key function. No free-form explanation is published.
    """
    choices = {f"c{i}": row for i, row in enumerate(job["candidates"])}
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--lab", action="store_true")
    args = parser.parse_args()
    if args.lab:
        config = sandbox_config()
        import simulated_engine as engine
        print("LAB_SIMULATION", flush=True)
    else:
        if not os.getenv("LL_WORKER_DSN") or not os.getenv("LL_MATCH_MODULE"):
            sys.exit("Configure a worker DSN and an approved local US08 module before starting")
        engine = importlib.import_module(os.environ["LL_MATCH_MODULE"])
        if not all(callable(getattr(engine, name, None)) for name in ("compare_text", "pair_key")):
            sys.exit("Missing US08 adapter")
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
