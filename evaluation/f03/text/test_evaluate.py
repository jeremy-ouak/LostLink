"""J09 offline tests. All data below is generated here, never read from F03."""
from contextlib import redirect_stdout
import csv
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evaluate as app
import score

IDS = [f"F03-{i:03}" for i in range(1, 41)]
CASES = {k: dict(case_id=k, category="תיקים", lost="תיק עם רוכסן צהוב. קוד 12345",
                 found="תרמיל עם ריצ׳רץ׳ צהוב. טלפון 0501234567") for k in IDS}
POOLS = {k: [IDS[(i + d) % 40] for d in (-2, -1, 0, 1, 2)] for i, k in enumerate(IDS)}
EXPECTED = "case_id,expected_match,reason_he\n" + "".join(
    f"{k},{str(i < 20).lower()},local-answer\n" for i, k in enumerate(IDS))
VERSIONS = dict(commit="1" * 40, engine="2" * 64, dataset="3" * 64, prompt="4" * 64,
            runner="5" * 64, model="test-model")
META = dict(VERSIONS, started="2026-12-28T00:00:00+00:00")


def answer(*labels):
    pairs = [{"label": k, "evidence": ["רוכסן צהוב", "רוכסן צהוב"]} for k in labels]
    part = {"text": json.dumps({"matches": pairs})}
    return json.dumps({"candidates": [{"finishReason": "STOP", "content": {"parts": [part]}}]}).encode()


def parse(text):
    return list(csv.DictReader(StringIO(text)))


class ScoringTests(unittest.TestCase):
    def render(self, rows, expected=EXPECTED):
        return score.render(CASES, POOLS, expected, dict(zip(IDS, rows)), META)

    def test_third_fourth_and_missing(self):
        rows = [dict(status="ok", order=POOLS[IDS[0]]),
                dict(status="ok", order=[IDS[39], IDS[0], IDS[2], IDS[1]]),
                dict(status="ok", order=[IDS[3]])]
        md, table, summary = self.render(rows)
        data = parse(table)
        self.assertEqual((data[0]["rank"], data[0]["top3"]), ("3", "true"))
        self.assertEqual((data[1]["rank"], data[1]["top3"]), ("4", "false"))
        self.assertEqual((data[2]["rank"], data[2]["outcome"]), ("", "missed"))
        self.assertIn("Top 3 1/3", summary)
        self.assertIn(CASES[IDS[0]]["lost"], md)
        self.assertNotIn("local-answer", md + table)

    def test_several_wrong_suggestions_count_once_in_a_negative_case(self):
        rows = [dict(status="ok", order=[]) for _ in IDS]
        rows[20]["order"] = POOLS[IDS[20]]
        _, table, summary = self.render(rows)
        self.assertEqual(parse(table)[21]["outcome"], "correct_empty")
        self.assertIn("Fausses alertes 1/20", summary)

    def test_valid_results_across_all_forty_cases(self):
        rows = [dict(status="ok", order=[k] if i < 20 else []) for i, k in enumerate(IDS)]
        _, table, summary = self.render(rows)
        self.assertEqual(len(parse(table)), 40)
        self.assertIn("Top 3 20/20 | Fausses alertes 0/20", summary)

    def test_unavailable_is_not_a_negative_decision(self):
        statuses = ["blocked", "error", "interrupted", "running", "invalid"]
        _, table, summary = self.render([dict(status=s, order=[]) for s in statuses])
        data = parse(table)
        self.assertIn("Valides 0/40 | Top 3 n/d | Fausses alertes n/d", summary)
        self.assertEqual([r["outcome"] for r in data[:6]], statuses + ["not_run"])
        self.assertTrue(all(not r["false_alarm"] and not r["top3"] for r in data))

    def test_bad_reference_table(self):
        for invalid in (EXPECTED.replace("true", "false", 1), EXPECTED.replace("true", "0", 1),
                        EXPECTED.replace(IDS[0], IDS[1]), EXPECTED.splitlines()[0], "wrong_header"):
            with self.subTest(), self.assertRaises(ValueError):
                self.render([], invalid)

    def test_bad_saved_prediction(self):
        for row in (dict(status="ok", order=[IDS[0]] * 2), dict(status="ok", order=[IDS[10]]),
                    dict(status="error", order=[IDS[0]]), dict(status="ok", order=[], detail="=X")):
            with self.subTest(), self.assertRaises(ValueError):
                self.render([row])


class ExecutionTests(unittest.TestCase):
    def start(self, replacement):
        value = replacement.start()
        self.addCleanup(replacement.stop)
        return value

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name) / "output"
        self.start(patch.object(app, "OUT", self.out))
        self.start(patch.object(app, "versions", return_value=VERSIONS.copy()))
        self.start(patch.object(app, "PAUSE", 0))
        self.start(patch("http.client.HTTPSConnection", side_effect=AssertionError("network")))
        self.key = self.start(patch.object(app, "secret", return_value="secret-for-test-only"))
        self.post = self.start(patch.object(app.matching_gemini, "_post", return_value=answer()))
        self.files = {"cases.json": json.dumps(list(CASES.values())), "pools.json": json.dumps(POOLS)}
        self.start(patch.object(app, "dataset_file", side_effect=self.files.__getitem__))

    def run_cli(self, *argv):
        with redirect_stdout(StringIO()) as stream:
            code = app.main(argv)
        self.assertNotIn("secret-for-test-only", stream.getvalue())
        return code, stream.getvalue()

    def history(self):
        content = (self.out / "run.json").read_text(encoding="utf-8")
        for text in ("secret-for-test-only", "רוכסן", "evidence", "local-answer", "0501234567"):
            self.assertNotIn(text, content)
        return json.loads(content)["history"]

    def test_offline_is_default(self):
        self.assertIn("aucun appel", self.run_cli()[1])
        self.assertFalse(self.out.exists())
        self.key.assert_not_called()
        self.post.assert_not_called()

    def test_bad_groups_fail_before_key(self):
        for broken in ([], [IDS[0]] * 5, IDS[1:6], IDS[:4] + ["foreign"], IDS[:5]):
            self.files["pools.json"] = json.dumps({**POOLS, IDS[0]: broken})
            with self.subTest(), self.assertRaises(app.Stop):
                self.run_cli("--live")
        self.key.assert_not_called()

    def test_bad_manifest(self):
        self.files["cases.json"] = json.dumps(list(CASES.values())[:-1])
        with self.assertRaises(app.Stop):
            self.run_cli("--live")
        self.post.assert_not_called()

    def test_limits(self):
        for args in (["--limit", "2"], ["--live", "--limit", "0"], ["--live", "--limit", "41"]):
            with self.subTest(), self.assertRaises(app.Stop):
                self.run_cli(*args)
        self.post.assert_not_called()

    def test_aliases_filter_and_order(self):
        self.post.return_value = answer("c4", "c2")
        self.run_cli("--live", "--limit", "1")
        self.assertEqual(self.post.call_count, 1)
        sent = json.loads(json.loads(self.post.call_args.args[1])["contents"][0]["parts"][0]["text"])
        self.assertEqual(sent["query"], "תיק עם רוכסן צהוב")
        self.assertEqual(list(sent["candidates"]), ["c0", "c1", "c2", "c3", "c4"])
        self.assertEqual(set(sent["candidates"].values()), {"תרמיל עם רוכסן צהוב"})
        self.assertEqual(self.history()[IDS[0]][0]["order"], [IDS[2], IDS[0]])

    def test_rejected_answer_is_recorded_once(self):
        self.post.side_effect = [answer("c7"), b"not-json", answer()]
        self.run_cli("--live", "--limit", "2")
        self.run_cli("--live", "--limit", "1")
        history = self.history()
        self.assertEqual([v[-1]["status"] for v in history.values()], ["invalid", "invalid", "ok"])
        self.assertEqual(history[IDS[2]][-1]["order"], [])

    def test_no_text_is_blocked_before_post(self):
        rows = list(CASES.values())
        rows[0] = dict(rows[0], lost="123")
        self.files["cases.json"] = json.dumps(rows)
        self.run_cli("--live", "--limit", "1")
        self.assertEqual(self.history()[IDS[0]][0]["status"], "blocked")
        self.post.assert_not_called()

    def test_quota_stops_and_resume_skips_completed(self):
        self.post.side_effect = [answer(), ConnectionError("gemini_http_429"), answer("c2")]
        self.assertEqual(self.run_cli("--live")[0], 2)
        self.assertEqual(self.post.call_count, 2)
        self.assertEqual(self.history()[IDS[1]][0]["detail"], "gemini_http_429")
        self.run_cli("--live", "--limit", "1")
        history = self.history()
        self.assertEqual([len(log) for log in history.values()], [1, 2])
        self.assertEqual(history[IDS[1]][1]["order"], [IDS[1]])

    def test_interruption_and_timeout(self):
        for failure, status in ((KeyboardInterrupt(), "interrupted"), (TimeoutError(), "error")):
            self.post.side_effect = failure
            self.assertEqual(self.run_cli("--live")[0], 2)
            self.assertEqual(self.history()[IDS[0]][-1]["status"], status)

    def test_unknown_failure_is_redacted(self):
        self.post.side_effect = ValueError("secret-for-test-only")
        self.run_cli("--live")
        self.assertEqual(self.history()[IDS[0]][0]["detail"], "unexpected_failure")

    def test_report_is_separate_and_complete_cases_are_never_replayed(self):
        self.assertEqual(self.run_cli("--live")[0], 0)
        self.run_cli("--live")
        self.assertEqual(self.post.call_count, 40)
        self.files["expected.csv"] = EXPECTED
        self.assertIn("Valides 40/40", self.run_cli("--report")[1])
        self.assertEqual(len(parse((self.out / "J09-108.csv").read_text(encoding="utf-8-sig"))), 40)
        self.assertIn("J09", (self.out / "J09-108.md").read_text(encoding="utf-8"))
        self.key.assert_called_once()
        self.assertEqual(self.post.call_count, 40)

    def test_resume_refuses_changed_model_or_prompt(self):
        self.run_cli("--live", "--limit", "1")
        for field in ("model", "prompt", "dataset", "engine", "runner"):
            with patch.object(app, "versions", return_value={**VERSIONS, field: "changed"}):
                with self.assertRaises(app.Stop):
                    self.run_cli("--live")
        self.assertEqual(self.post.call_count, 1)

    def test_partial_report_after_recovery(self):
        self.post.side_effect = [TimeoutError(), answer("c2")]
        self.run_cli("--live")
        self.run_cli("--live", "--limit", "1")
        self.files["expected.csv"] = EXPECTED
        self.assertIn("Valides 1/40", self.run_cli("--report")[1])
        doc = (self.out / "J09-108.md").read_text(encoding="utf-8")
        self.assertIn("× 2", doc)

    def test_no_predictions_no_report(self):
        with self.assertRaises(app.Stop):
            self.run_cli("--report")
        self.assertFalse((self.out / "J09-108.csv").exists())


class InputTests(unittest.TestCase):
    def test_closed_pipe_is_not_a_secret_prompt(self):
        with patch.object(app.sys, "stdin", StringIO("do-not-read")), self.assertRaises(app.Stop):
            app.secret()

    def test_prompt_with_an_empty_key(self):
        with patch.object(app.sys, "stdin") as src, patch.object(app.sys, "stderr") as err:
            src.isatty.return_value = err.isatty.return_value = True
            with patch.object(app.getpass, "getpass", return_value="  "), self.assertRaises(app.Stop):
                app.secret()
            with patch.object(app.getpass, "getpass", side_effect=EOFError), self.assertRaises(app.Stop):
                app.secret()
            with patch.object(app.getpass, "getpass", return_value="demo"):
                self.assertEqual(app.secret(), "demo")

    def test_integrity_ignores_windows_line_endings_only(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(app, "HERE", Path(folder)):
            f = Path(folder) / "mock.json"
            f.write_bytes(b"[]\r\n")
            with patch.dict(app.FROZEN, {f.name: app.digest(b"[]\n")}):
                self.assertEqual(app.dataset_file(f.name), "[]\r\n")
                f.write_bytes(b"[1]\n")
                with self.assertRaises(app.Stop):
                    app.dataset_file(f.name)


if __name__ == "__main__":
    unittest.main()
