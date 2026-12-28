"""Guard the public entry point, including failure before reserving work."""
from contextlib import redirect_stderr, redirect_stdout
import io
import os
import unittest
from unittest.mock import patch
from uuid import UUID

import report_jobs as worker


class EngineDispatch(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.out = io.StringIO()

    def invoke(self, *args):
        with redirect_stderr(self.out), redirect_stdout(self.out):
            worker.main([*args, "--once"])

    def test_missing_or_bad_key_never_claims(self):
        os.environ.update(LL_LAB="isolated-demo", LL_WORKER_DSN="test-dsn")
        with patch.object(worker.psycopg, "connect") as connect:
            for args in ([], ["--lab", "--live"]):
                for key in ("", "unsafe value", "bad\nkey"):
                    os.environ["GEMINI_API_KEY"] = key
                    with self.assertRaisesRegex(SystemExit, "GEMINI_API_KEY"):
                        self.invoke(*args)
            connect.assert_not_called()

    def test_lab_requires_explicit_mode_and_isolation(self):
        os.environ["GEMINI_API_KEY"] = "not-a-real-key"
        with patch.object(worker.psycopg, "connect") as connect:
            for args in (["--lab", "--live"], ["--lab", "--simulate"], ["--simulate"], ["--live"]):
                with self.assertRaises(SystemExit):
                    self.invoke(*args)
            os.environ["LL_LAB"] = "isolated-demo"
            with self.assertRaises(SystemExit):
                self.invoke("--lab")
            os.environ["SUPABASE_URL"] = "https://example.invalid"
            with self.assertRaises(SystemExit):
                self.invoke("--lab", "--live")
            connect.assert_not_called()

    def test_server_rejects_an_arbitrary_module(self):
        os.environ.update(LL_WORKER_DSN="test-dsn", GEMINI_API_KEY="not-a-real-key",
                          LL_MATCH_MODULE="simulated_engine")
        with patch.object(worker.psycopg, "connect") as connect:
            with self.assertRaisesRegex(SystemExit, "matching_engine"):
                self.invoke()
            connect.assert_not_called()

    def test_live_and_server_use_the_same_engine_and_redact_secrets(self):
        os.environ.update(LL_LAB="isolated-demo", LL_WORKER_DSN="private-dsn",
                          GEMINI_API_KEY="offline-only", LL_MATCH_MODULE="matching_engine")
        with patch.object(worker.psycopg, "connect") as connect, \
                patch.object(worker, "cycle", return_value="idle") as cycle:
            for args in ([], ["--lab", "--live"]):
                self.invoke(*args)
                self.assertIs(cycle.call_args.args[1], worker.matching_engine)
                self.assertTrue(connect.call_args.kwargs["autocommit"])
        self.assertEqual(cycle.call_count, 2)
        self.assertNotIn("offline-only", self.out.getvalue())
        self.assertNotIn("private-dsn", self.out.getvalue())

    def test_excluded_candidate_is_not_recorded_as_a_miss(self):
        job = {"id": str(UUID(int=1)), "kind": "lost", "v": 1, "text": "תיק כחול",
               "candidates": [{"id": str(UUID(int=2)), "v": 1, "text": "contact@example.invalid"},
                              {"id": str(UUID(int=3)), "v": 4, "text": "תיק כחול"}]}
        with patch.object(worker.matching_engine, "compare_text", return_value=["c0"]) as compare, \
                redirect_stdout(self.out):
            pairs = worker.compare(job, worker.matching_engine)
        compare.assert_called_once_with("תיק כחול", {"c0": "תיק כחול"})
        self.assertEqual(pairs, [{"id": str(UUID(int=3)), "v": 4, "hit": True}])
        self.assertEqual(self.out.getvalue().strip(), "skipped_unusable_text 1")
