"""Optional J07 check after integration. No Gemini, database, worker loop or DSN."""
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]


def offline(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto", "socket.sendmsg"}:
        raise RuntimeError("offline check")


def main():
    path = ROOT / "worker/report_jobs.py"
    if not path.is_file():
        sys.exit("J07 | STOP | worker/report_jobs.py absent. Run after integrating PR 8.")
    sys.addaudithook(offline)
    sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend/tests")]
    from test_matching_flow import MatchingFlowTests

    spec = importlib.util.spec_from_file_location("report_jobs", path)
    worker = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(worker)
    except ModuleNotFoundError as error:
        if error.name == "psycopg":
            sys.exit("J07 | STOP | Use the Python environment from worker/requirements.txt.")
        raise

    def cycle(job, engine):
        # Exercise the team's actual dispatch logic, replacing the two DB calls.
        db = object()
        with patch.object(worker, "claim", return_value=job) as claim, \
             patch.object(worker, "finish", return_value="observed") as finish:
            result = worker.cycle(db, engine)
        claim.assert_called_once_with(db)
        finish.assert_called_once()
        target, leased, state, *rows = finish.call_args.args
        if target is not db or leased != job or result != "observed" or len(rows) > 1:
            raise AssertionError("Unexpected worker contract")
        return state, list(rows[0]) if rows else []

    class IntegratedFlow(MatchingFlowTests):
        pass

    IntegratedFlow.cycle = staticmethod(cycle)
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(IntegratedFlow)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.testsRun or not result.wasSuccessful() or result.skipped:
        return 1
    print(f"J07 | {result.testsRun} worker checks OK | SQL and Gemini simulated")
    return 0


if __name__ == "__main__":
    sys.exit(main())
