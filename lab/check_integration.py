"""J07 on an empty, isolated lab. Offline by default. Synthetic data only. Use --live for the server test."""
import argparse
from contextlib import ExitStack, redirect_stdout
from datetime import datetime, timezone
import getpass
import io
import json
import os
from pathlib import Path
import sys
import time
from unittest.mock import patch
import warnings

import httpx
import psycopg

from check_summaries import URL, require

HERE = Path(__file__).resolve().parent
if HERE.name == "lab":
    sys.path.insert(0, str(HERE.parent / "worker"))
import report_jobs as worker
import matching_gemini as gemini
from matching_text import object_description


def development_cases():
    path = HERE / "cases.json"
    if HERE.name == "lab":
        path = HERE.parent / "backend/tests/fixtures/text_matching/cases.json"
    return {row["case_id"]: row for row in json.loads(path.read_text(encoding="utf-8"))}


def live_secret(limit):
    if os.getenv("GEMINI_API_KEY"):
        return os.environ["GEMINI_API_KEY"]
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise SystemExit("Interactive server terminal required")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            return getpass.getpass(f"Cle Gemini masquee sur le serveur ({limit} appels au maximum) > ")
    except (getpass.GetPassWarning, EOFError, KeyboardInterrupt, OSError):
        raise SystemExit("Cancelled before the first call") from None


def response(evidence):
    matches = [{"label": "c0", "evidence": evidence}] if evidence else []
    part = {"text": json.dumps({"matches": matches})}
    answer = {"finishReason": "STOP", "content": {"parts": [part]}}
    return 200, json.dumps({"candidates": [answer]}).encode()


def once():
    # Exercise the exact CLI dispatch and real lab_runner connection. Keep
    # the banner internal so offline runs never claim to have called Gemini.
    output = io.StringIO()
    with redirect_stdout(output):
        worker.main(["--lab", "--live", "--once"])
    lines = output.getvalue().splitlines()
    require(len(lines) == 2 and lines[0] == "LAB_MATCHING_ENGINE_GEMINI", "Wrong engine")
    return lines[1]


def scenario(db, clients, case, first, category, evidence, retry, live, edits):
    second = "found" if first == "lost" else "lost"
    ids = {}
    calls = 0
    real_exchange = gemini._exchange
    texts = {k: case[k] for k in ("lost", "found")}
    def expected_body(source, other):
        def clean(kind):
            return object_description({"description": texts[kind]})
        return gemini._encode(clean(source), {"c0": clean(other)})
    expected = expected_body(second, first)
    quotes = evidence
    limit = 1 + retry

    def exchange(key, body, deadline, sockets):
        # The live check must never forward arbitrary data from a lab browser.
        nonlocal calls
        calls += 1
        if calls > limit or body != expected:
            raise ValueError("unexpected_test_batch")
        if retry and calls == 1:
            return 503, b""
        if live:
            return real_exchange(key, body, deadline, sockets)
        return response(quotes)

    def login(kind):
        actor = "a" if kind == "lost" else "b"
        res = clients[kind].post("/api/auth/login", json={"email": actor+"@example.org", "password": "lab-only"})
        require(res.status_code == 200, "Lab login")

    def post(kind):
        login(kind)
        row = dict(report_type=kind, category_code=category, event_start="2026-12-20T07:00:00Z",
                   location_kind="known", location_label="Test", description=case[kind])
        res = clients[kind].post("/api/reports", files={"data": (None, json.dumps(row))})
        require(res.status_code == 201, "Lab report creation")
        ids[kind] = res.json()["report_id"]
        require(clients[kind].post("/api/auth/logout").status_code == 204, "Logout")

    def counts():
        return db.execute("""select (select count(*) from lostlink_private.comparisons),
            (select count(*) from lostlink_private.suggestion_events),
            (select count(*) from lostlink_private.summary_grants)""").fetchone()

    def state(kind):
        return db.execute("select status, attempts from public.match_requests where report_id=%s",
                          (ids[kind],)).fetchone()

    def reasons(status, size=0, reader="lost"):
        res = clients[reader].get("/api/reports/" + ids["lost"] + "/match-reasons")
        require(res.status_code == status and res.headers.get("cache-control") == "no-store", "Private reasons")
        if status == 200:
            rows = res.json()["suggestions"]
            require(len(rows) == size and all(set(row) == {"report_type", "category_code", "reason_he"}
                    and row["report_type"] == "found" and row["category_code"] == category for row in rows),
                    "Reason projection")

    try:
        with patch.object(gemini, "_exchange", exchange):
            post(first)
            require(state(first) == ("pending", 0) and once() == "empty" and calls == 0, "First sweep")
            require(state(first) == ("completed", 1) and counts() == (0, 0, 0), "First completion")
            post(second)
            require(state(second) == ("pending", 0), "Second request")
            outcome = once()
            if retry:
                require(outcome == "retry" and state(second) == ("pending", 1), "503 did not requeue")
                ready, delay = db.execute("""select ready_at, extract(epoch from ready_at-now())
                    from public.match_requests where report_id=%s""", (ids[second],)).fetchone()
                require(0 < delay <= 5, "Unexpected retry delay")
                print("503 simulated | pending | next", ready.astimezone(timezone.utc).isoformat(timespec="seconds"))
                require(counts() == (0, 0, 0) and once() == "idle" and calls == 1, "Early retry")
                time.sleep(float(delay) + 0.1)
                outcome = once()
            require(outcome in ("suggested", "empty"), "Decision unavailable: " + outcome)
            require(state(second) == ("completed", 1 + retry), "Wrong request or attempt")
            hit = int(outcome == "suggested")
            require(counts() == (1, hit, 0), "Unexpected comparison, event or permission")
            pair = (ids["lost"], ids["found"])
            require(db.execute("""select suggested from lostlink_private.comparisons
                where loss_id=%s and loss_version=1 and found_id=%s and found_version=1""",
                pair).fetchone() == (bool(hit),), "Pair order")
            # Replay an already committed job, even after the worker has exited.
            db.execute("update public.match_requests set status='pending',ready_at=now() where report_id=%s",
                       (ids[second],))
            require(once() == "replay" and calls == 1 + retry and counts() == (1, hit, 0), "Duplicate")
            history = db.execute("""select outcome from lostlink_private.job_history
                where report_id=%s order by recorded_at""", (ids[second],)).fetchall()
            sequence = ["claimed"] + (["retry", "claimed"] if retry else []) + [outcome, "claimed", "replay"]
            require([r[0] for r in history] == sequence, "Queue history")
            reasons(401)
            login("lost")
            login("found")
            reasons(404, reader="found")
            reasons(200)
            db.execute("insert into lostlink_private.summary_grants(loss_id,found_id) values(%s,%s)", pair)
            reasons(200, hit)
            db.execute("delete from lostlink_private.summary_grants where loss_id=%s and found_id=%s", pair)
            reasons(200)
            print(datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  case["case_id"], first, "then", second, "v1/1 empty", *sequence,
                  "comparisons=1", f"events={hit}", "grants=0")
            correct = hit == bool(evidence)
            if edits and evidence:
                # Change each side in turn. The server queues the changed
                # report and revokes any old grant before the next sweep.
                for client in clients.values():
                    require(client.post("/api/auth/logout").status_code == 204, "Logout before edit")
                events = hit
                for step, (source, other) in enumerate([("lost", "found"), ("found", "lost")], 1):
                    db.execute("insert into lostlink_private.summary_grants(loss_id,found_id) values(%s,%s)", pair)
                    texts[source] += " כיס קטן" if category == "bags" else " פס כחול"
                    db.execute("update public.reports set description=%s where id=%s", (texts[source], ids[source]))
                    require(state(source) == ("pending", 0) and counts() == (step, events, 0), "Stale grant")
                    expected = expected_body(source, other)
                    quotes = evidence if source == second else evidence[::-1]
                    limit += 1
                    decision = once()
                    require(decision in ("suggested", "empty") and calls == limit, "Edit: " + decision)
                    positive = decision == "suggested"
                    events += positive
                    correct = correct and positive
                    require(counts() == (step + 1, events, 0), "Version count")
                    require(db.execute("""select suggested from lostlink_private.comparisons where
                        loss_id=%s and found_id=%s and loss_version=2 and found_version=%s""",
                        (*pair, step)).fetchone() == (positive,), "Wrong version")
                    require(state(source) == ("completed", 1) and once() == "idle", "Extra work")
                    print(case["case_id"], "edited", source, f"v2/{step}", decision,
                          f"comparisons={step+1}", f"events={events}", "grants=0")
            return correct
    finally:
        for ref in ids.values():
            db.execute("delete from public.reports where id=%s", (ref,))


def run(live, retry_first=False, edits=False):
    config = worker.sandbox_config()
    cases = development_cases()
    with ExitStack() as stack:
        db = stack.enter_context(psycopg.connect(**dict(config, user="postgres"), autocommit=True))
        require(db.execute("""select current_database()='lostlink_e1_sandbox'
            and not exists (select from public.reports) and not exists (select from public.match_requests)
            and to_regprocedure('public.ll_match_reasons(uuid)') is not null""").fetchone()[0],
            "Use an empty local lab with migrations 001-007 and no other workers")
        key = live_secret(6 if edits else 2) if live else "offline-only"
        stack.enter_context(patch.dict(os.environ, {"GEMINI_API_KEY": key, "LL_MATCH_MODULE": "matching_engine"}))
        worker.server_engine()
        if not live:
            stack.enter_context(patch("http.client.HTTPSConnection", side_effect=AssertionError("offline")))
        clients = {k: stack.enter_context(httpx.Client(base_url=URL, headers={"Origin": URL}, trust_env=False))
                   for k in ("lost", "found")}
        print(datetime.now(timezone.utc).isoformat(timespec="seconds"), "matching_engine",
              gemini.MODEL if live else "OFFLINE | simulated Gemini HTTP")
        if live and retry_first:
            print("DEV-007 | simulated 503 before the first real request")
        bag = ("DEV-007", "lost", "bags", ["רוכסן צבע לימון", "רוכסן צהוב"], retry_first)
        tests = [bag, ("DEV-006", "found", "keys", ["שלושה כפתורים", "שלושה לחצנים"], False)]
        if not live:
            tests.extend([("DEV-005", "lost", "electronics", [], False), (*bag[:-1], True)])
        results = [scenario(db, clients, cases[name], first, cat, evidence, retry, live,
                            (not live or edits) and index < 2)
                   for index, (name, first, cat, evidence, retry) in enumerate(tests)]
        require(not db.execute("select count(*) from public.reports").fetchone()[0], "Check lab cleanup")
        if not all(results):
            raise SystemExit("Decision differs from the DEV expectation. Review with Jeremy.")
        print("J07_LIVE_OK" if live else "J07_INTEGRATION_OFFLINE_OK", len(results), "scenarios")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Up to two Gemini requests, six with --edits")
    parser.add_argument("--edits", action="store_true", help="Also check both edited reports in live mode")
    parser.add_argument("--retry-first", action="store_true", help="Simulate a 503 before the live bag test")
    args = parser.parse_args()
    if args.retry_first and not args.live:
        parser.error("--retry-first requires --live")
    try:
        run(args.live, args.retry_first, args.edits)
    except (psycopg.Error, httpx.HTTPError):
        sys.exit("Lab unavailable. Check database, demo service and migrations 001-007.")
    except RuntimeError as error:
        sys.exit(str(error))
