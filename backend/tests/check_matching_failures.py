"""AB#111. Run only in the empty, disposable integration lab. No Gemini calls."""
from contextlib import contextmanager
import http.client
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


@contextmanager
def as_role(db, role):
    db.execute("set local role " + role)
    try:
        yield
    finally:
        # A failed SQL command already aborts this transaction.
        if db.info.transaction_status.name != "INERROR":
            db.execute("reset role")


def post(db, kind, text):
    account = ("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa" if kind == "lost"
               else "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
    with as_role(db, "authenticated"):
        db.execute("select set_config('request.jwt.claims',%s,true)",
                   (json.dumps({"sub": account, "is_anonymous": False}),))
        return db.execute("""select public.ll_create_report(
            %s,'bags',now(),'known',%s,now(),'lab') ->> 'report_id'""",
            (kind, text)).fetchone()[0]


def counts(db):
    return db.execute("""select (select count(*) from public.reports),
        (select count(*) from public.match_requests),
        (select count(*) from lostlink_private.comparisons),
        (select count(*) from lostlink_private.suggestion_events),
        (select count(*) from lostlink_private.summary_grants)""").fetchone()


def run_case(db, worker, engine, fixture, name, replies, expected):
    def cycle():
        with as_role(db, "lab_runner"):
            return worker.cycle(db, engine)

    def state():
        return db.execute("""select status, attempts, lease is null and lease_until is null,
            ready_at > now() from public.match_requests where report_id=%s""",
            (found,)).fetchone()

    gemini = engine.matching_gemini
    with patch.object(gemini, "_exchange", side_effect=replies) as wire:
        loss = post(db, "lost", fixture.LOSS)
        require(cycle() == "empty" and not wire.called, "Unexpected first sweep")
        found = post(db, "found", fixture.FIND)
        leases = set()
        previous = None
        finish = worker.finish

        def commit_current(conn, current, *args):
            # Re-submit the old lease while the new reservation is still active.
            if previous is not None:
                require(finish(conn, previous, "ok") == "stale", "Old result accepted")
            return finish(conn, current, *args)

        for attempt in range(1, len(replies) + 1):
            with patch.object(worker, "finish", wraps=commit_current) as saved:
                outcome = cycle()
                require(saved.call_count == 1 and wire.call_count == attempt, "Attempt count")
                job = saved.call_args.args[1]
            require(job["id"] == found and job["v"] == 1 and job["lease"] not in leases,
                    "Request changed or reservation reused")
            require([row["id"] for row in job["candidates"]] == [loss], "Unexpected candidate")
            leases.add(job["lease"])
            if attempt == len(replies):
                break
            require(outcome == "retry" and state() == ("pending", attempt, True, True),
                    "Temporary failure was not deferred")
            require(counts(db) == (2, 2, 0, 0, 0), "Provider failure produced a result")
            require(cycle() == "idle" and wire.call_count == attempt, "Retried too early")
            previous = job
            # now() is fixed within this rollback-only transaction. Advance only the fixture.
            db.execute("update public.match_requests set ready_at=now() where report_id=%s",
                       (found,))

        final = "failed" if expected == "failed" else "completed"
        require(outcome == expected and state()[:3] == (final, len(replies), True),
                "Wrong terminal state")
        total = int(expected != "failed")
        hit = int(expected == "suggested")
        before = counts(db)
        require(before == (2, 2, total, hit, 0), "Unexpected comparison, event or grant")
        rows = db.execute("""select suggested from lostlink_private.comparisons
            where loss_id=%s and loss_version=1 and found_id=%s and found_version=1""",
            (loss, found)).fetchall()
        require(rows == ([(bool(hit),)] if total else []), "Incorrect pair")
        require(cycle() == "idle", "Unexpected automatic retry")
        if total:
            db.execute("""update public.match_requests set status='pending',ready_at=now()
                          where report_id=%s""", (found,))
            require(cycle() == "replay" and state()[0] == "completed", "Replay failed")
        require(counts(db) == before and wire.call_count == len(replies), "Duplicate work")
        print("J10 |", name, "|", expected, "| attempts", len(replies),
              "| comparisons", total, "| events", hit, "| grants 0")


def main():
    require(os.getenv("LL_LAB") == "isolated-demo" and not os.getenv("SUPABASE_URL"),
            "Use the dedicated local lab")
    require(not any(k.startswith(("PG", "SUPABASE_", "GEMINI_")) for k in os.environ),
            "Use a clean lab without external settings")
    here = Path(__file__).resolve().parent
    if here.name == "tests":
        sys.path[:0] = [str(here), str(here.parent), str(here.parents[1] / "worker")]
    else:
        sys.path.insert(0, str(here))
    import psycopg
    import report_jobs as worker
    import matching_engine as engine
    import test_matching_failures as fixture
    config = worker.sandbox_config()
    require(config["dbname"] == "lostlink_e1_sandbox" and
            (config["host"], config["port"]) in {("database", 5432), ("127.0.0.1", 55438)},
            "Unexpected lab configuration")
    ok = fixture.matches(fixture.HIT)
    down = (503, b"")
    fraud = fixture.matches(fixture.HIT, dict(fixture.HIT, label="c99"))
    scenarios = [
        ("timeout + no match", [TimeoutError(), fixture.matches()], "empty"),
        ("503 + invalid JSON", [down, fixture.provider('{"matches":[')], "failed"),
        ("timeout + foreign label", [TimeoutError(), fraud], "failed"),
        ("503 + timeout + recovery", [down, TimeoutError(), ok], "suggested"),
    ]
    with patch.dict(os.environ, {"GEMINI_API_KEY": "offline-test"}), \
         patch.object(http.client, "HTTPSConnection", side_effect=AssertionError("offline")), \
         psycopg.connect(**dict(config, user="postgres"), autocommit=True) as db:
        empty = (0, 0, 0, 0, 0)
        with db.transaction(force_rollback=True):
            db.execute("set local lock_timeout='2s'")
            db.execute("set local statement_timeout='10s'")
            db.execute("lock table public.reports, public.match_requests in share row exclusive mode nowait")
            require(counts(db) == empty, "Empty lab required")
            for name, replies, expected in scenarios:
                with db.transaction(force_rollback=True):
                    run_case(db, worker, engine, fixture, name, replies, expected)
                require(counts(db) == empty, "Scenario cleanup failed")
        require(counts(db) == empty, "Rollback failed")
    print("J10_LAB_OK | 4 scenarios | simulated Gemini | rollback OK")


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as error:
        sys.exit("J10 | STOP | " + str(error))
    except Exception as error:
        sys.exit("J10 | STOP | Check the isolated lab | " + type(error).__name__)
