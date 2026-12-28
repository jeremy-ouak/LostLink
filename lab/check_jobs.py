"""US06/10, real FastAPI + disposable PostgreSQL, simulated matcher only.
Run before creating examples in a fresh lab. No truncation. Remove only our own fixture IDs.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
import json
import os
import subprocess
import sys
import time

import httpx
import psycopg
from check_summaries import URL, require
from report_jobs import claim, compare, cycle, finish, sandbox_config
import simulated_engine as sim

ROOT = "/api/reports"
JOB = Path(__file__).with_name("report_jobs.py")
if not JOB.exists():
    JOB = Path(__file__).parents[1] / "worker/report_jobs.py"


class Temporary:
    pair_key = staticmethod(sim.pair_key)

    @staticmethod
    def compare_text(*args):
        raise TimeoutError("PRIVATE_TEST")


class Invalid(Temporary):
    @staticmethod
    def compare_text(*args):
        return ["outside_the_batch"]


def launch():
    done = subprocess.run([sys.executable, "-B", str(JOB), "--lab", "--simulate", "--once"],
                          capture_output=True, text=True, timeout=15, check=True)
    require(not done.stderr and done.stdout.splitlines()[0] == "LAB_SIMULATION", "Worker output")
    lines = done.stdout.splitlines()
    require(len(lines) == 2 and lines[1] in {"empty", "idle", "suggested", "replay"}, "Unexpected log")
    return lines[1]


def run():
    config = sandbox_config()
    ids = []
    with ExitStack() as stack:
        db = stack.enter_context(psycopg.connect(**dict(config, user="postgres"), autocommit=True))
        w = stack.enter_context(psycopg.connect(**config, autocommit=True))
        def one(sql, args=()):
            return db.execute(sql, args).fetchone()[0]

        require(one("select current_database()") == "lostlink_e1_sandbox", "Lab only")
        require(one("select count(*) from public.reports") == 0, "Start with an empty lab")
        for sql in ("select * from public.reports", "select * from lostlink_private.summary_grants",
                    "select * from lostlink_private.comparisons"):
            try:
                w.execute(sql)
                raise RuntimeError("Direct worker access")
            except psycopg.errors.InsufficientPrivilege:
                pass
        require(not one("select has_function_privilege('authenticated','lostlink_private.claim_job()','execute')")
                and not one("select has_column_privilege('authenticated','public.match_requests','lease','select')"),
                "Unexpected browser permissions")

        def client():
            return stack.enter_context(httpx.Client(base_url=URL, headers={"Origin": URL}, trust_env=False))
        a, b, guest = client(), client(), client()
        for i in range(60):
            try:
                if guest.get("/openapi.json").status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.25)

        for resource in ("/sprint2/", "/sprint2/style.css", "/sprint2/app.js",
                         "/sprint2/journey.svg", "/reportsApi.js"):
            require(guest.get(resource).status_code == 200, "Missing demo resource")
        print("SITE_RESOURCES_OK")
        def login(c, label):
            c.post("/api/auth/login", json={"email": label+"@example.org", "password": "lab-only"}).raise_for_status()
        def post(c, kind, text):
            payload = dict(report_type=kind, category_code="bags", event_start="2026-12-15T07:00:00Z",
                           location_kind="known", location_label="Campus", description=text)
            r = c.post(ROOT, files={"data": (None, json.dumps(payload))})
            require(r.status_code == 201, "Save")
            ref = r.json()["report_id"]
            ids.append(ref)
            return ref
        def get(c, suffix="", expected=200):
            r = c.get(ROOT+suffix)
            require(r.status_code == expected and r.headers.get("cache-control") == "no-store", "Read")
            require("PRIVATE_TEST" not in r.text and "owner_id" not in r.text, "Private data")
            return r.json()
        def cleanup():
            for ref in ids:
                db.execute("delete from public.reports where id=%s", (ref,))
            ids.clear()
        stack.callback(cleanup)
        def counts():
            return tuple(one("select count(*) from lostlink_private."+name)
                         for name in ("comparisons","suggestion_events"))
        def requeue(ref):
            db.execute("update public.match_requests set status='pending',ready_at=now() where report_id=%s", (ref,))
        def change(ref, text):
            db.execute("update public.reports set description=%s where id=%s", (text,ref))
        def state(ref, value):
            db.execute("update public.reports set status=%s where id=%s", (value,ref))

        login(a, "a")
        login(b, "b")
        require(get(a) == get(b) == {"reports":[]}, "Empty list")
        get(guest, "", 401)
        loss = post(a,"lost","תיק כחול")
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: launch(), range(2)))
        require(sorted(results) == ["empty","idle"], "Exclusive reservation")
        print("CLAIM_OK 2 processes -> 1 empty, 1 idle")
        find = post(b,"found","נמצא תיק")
        for s in ("pending_match","searching","awaiting_return","cancelled","returned"):
            state(loss,s)
            state(find,s)
            for c, own, other in [(a,loss,find),(b,find,loss)]:
                visible = get(c,"?owner_id=other")["reports"]
                require(len(visible)==1 and visible[0]["report_id"]==own and visible[0]["status"]==s, "List")
                detail = get(c,"/"+own)
                require(detail["status"]==s and detail["match_status"]==visible[0]["match_status"], "Detail")
                require(bool(detail["allowed_actions"]) == (s in ("pending_match","searching")), "Actions")
                get(c,"/"+other,404)
                get(guest,"/"+own,401)
            print("OWNER_OK",s,"A/B 200 cross 404 guest 401")
        require(b.post(ROOT+"/"+find+"/clues",json={"private_clues":"PRIVATE_TEST"}).status_code==404,
                "Closed find still accepts clues")
        require(cycle(w,sim)==cycle(w,sim)=="inactive" and counts()==(0,0), "Inactive")
        cleanup()

        # Both publication orders. Losing the session does not remove the request.
        for order in ("lost","found"):
            if order=="lost":
                loss=post(a,"lost","תיק כחול")
            else:
                find=post(b,"found","נמצא תרמיל")
            require(launch()=="empty", "First report")
            if order=="lost":
                find=post(b,"found","נמצא תיק")
                ref=find
            else:
                loss=post(a,"lost","תרמיל ירוק")
                ref=loss
            for c in (a,b):
                require(c.post("/api/auth/logout").status_code==204, "Logout")
                get(c,"",401)
            require(cycle(w,Temporary)=="retry" and claim(w) is None, "Retry not delayed")
            pending=one("select status='pending' and ready_at>now() from public.match_requests where report_id=%s",(ref,))
            require(pending and counts()==(0,0), "Retry")
            delay=one("select extract(epoch from ready_at-now()) from public.match_requests where report_id=%s",(ref,))
            time.sleep(max(0,float(delay)+0.05))
            require(launch()=="suggested" and counts()==(1,1),"Recovery")
            login(a,"a")
            login(b,"b")
            require(get(a)["reports"][0]["match_status"]==get(a,"/"+loss)["match_status"]=="completed","Reload")
            require(get(a,"/"+loss)["status"]=="searching","Ongoing search after sweep")
            path="/"+loss+"/found-summaries"
            require(get(a,path)=={"summaries":[]},"Grant created by engine")
            db.execute("insert into lostlink_private.summary_grants(loss_id,found_id) values(%s,%s)",(loss,find))
            require(get(a,path)=={"summaries":[{"report_type":"found","category_code":"bags"}]},"Grant")
            get(b,path,404)
            get(a,"/"+find,404)
            db.execute("delete from lostlink_private.summary_grants where loss_id=%s",(loss,))
            require(get(a,path)=={"summaries":[]},"Revocation")
            requeue(ref)
            require(launch()=="replay" and counts()==(1,1),"Restart after commit")
            requeue(ref)
            old=claim(w)
            db.execute("update public.match_requests set lease_until=now() where report_id=%s",(ref,))
            require(launch()=="replay" and finish(w,old,"ok")=="stale" and counts()==(1,1),"Fence")
            db.execute("insert into lostlink_private.summary_grants(loss_id,found_id) values(%s,%s)",(loss,find))
            change(loss, "תיק תרמיל כחול")
            require(get(a,path)=={"summaries":[]},"Stale grant")
            require(cycle(w,sim)=="suggested" and counts()==(2,2),"New loss version")
            change(find,"תיק תרמיל נמצא בקמפוס")
            require(cycle(w,sim)=="suggested" and counts()==(3,3),"New find version")
            change(loss,"תיק ירוק")
            old=claim(w)
            change(find,"תיק חדש")
            require(finish(w,old,"ok",compare(old,sim))=="superseded" and counts()==(3,3), "Stale candidate")
            old=claim(w)
            change(find,"תיק כחול חדש")
            require(finish(w,old,"ok",compare(old,sim))=="stale" and counts()==(3,3),"Stale source")
            requeue(loss)
            with psycopg.connect(**config,autocommit=True) as w2:
                jobs=[(c,claim(c)) for c in (w,w2)]
                def submit(pair):
                    con,job=pair
                    return finish(con,job,"ok",compare(job,sim))
                with ThreadPoolExecutor(2) as pool:
                    require(sorted(pool.map(submit,jobs))==["suggested","superseded"],"Concurrent commit")
            require(counts()==(4,4),"Double event")
            change(find,"אוזניות")
            require(cycle(w,Invalid)=="failed" and counts()==(4,4),"Invented reference")
            requeue(find)
            require(cycle(w,sim)=="empty" and counts()==(5,4),"Valid negative")
            state(loss,"cancelled")
            state(find,"returned")
            require(cycle(w,sim)==cycle(w,sim)=="inactive" and counts()==(5,4),"Inactive pair")
            print("JOBS_OK",order,"first: retry +5s, restart, no grant / grant / revoke, replay 1/1, edits 2/2 3/3, race 4/4, negative 5/4")
            cleanup()
        post(a,"lost","תיק כחול")
        post(a,"found","תיק כחול")
        require(cycle(w,sim)==cycle(w,sim)=="empty" and counts()==(0,0), "Same owner")
        print("US06_US10_LAB_OK simulated matching only")


if __name__ == "__main__":
    run()
