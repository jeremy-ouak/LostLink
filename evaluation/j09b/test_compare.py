"""AB#110. Synthetic cases, no external model, Git checkout or answer file."""
import contextlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import compare as app


def encode(obj):
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")


def fixture(values=(4, 0)):
    # Intentionally artificial, unrelated to any of the team's evaluated cases.
    cases = [dict(id=f"B{i:03}", category="keys", query=f"שאלה מדומה {i}",
                  candidates=[f"אפשרות מדומה {i} {j}" for j in range(1, 6)])
             for i in range(1, len(values) + 1)]
    key = encode(dict(schema="J09B-1", nonce="f"*32, answers=[
        dict(id=case["id"], expected=x) for case, x in zip(cases, values)]))
    return dict(schema="J09B-1", cases=cases, commitment=app.digest(key)), key


class SampleTests(unittest.TestCase):
    def test_public_order_and_private_key(self):
        sample, key = fixture()
        parsed = app.public_cases(encode(sample))
        self.assertEqual(parsed, sample)
        self.assertEqual(app.answers(parsed, key), {"B001": 4, "B002": 0})

    def test_no_extra_data_in_case_file(self):
        for extra in ("answers", "expected", "name"):
            doc, _ = fixture()
            doc["cases"][0][extra] = 1
            with self.assertRaises(app.Stop):
                app.public_cases(encode(doc))

    def test_schema_and_order(self):
        for change in ({"id": "B002"}, {"category": "other"}, {"candidates": ["x"]*4},
                       {"query": "a b c"}, {"query": "עב\nרית"}, {"query": "א"*501}):
            doc, _ = fixture()
            doc["cases"][0].update(change)
            with self.assertRaises(app.Stop):
                app.public_cases(encode(doc))

    def test_no_repeated_descriptions(self):
        doc, _ = fixture()
        doc["cases"][1]["candidates"][4] = "שאלה  מדומה 1"
        with self.assertRaises(app.Stop):
            app.public_cases(encode(doc))

    def test_expected_positions_and_both_classes(self):
        for values in ((1, 2), (0, 0), (0, 6), (0, -1), (0, True), (0, "2")):
            doc, key = fixture(values)
            with self.assertRaises(app.Stop):
                app.answers(doc, key)

    def test_commitment_binds_exact_answer_file(self):
        doc, key = fixture()
        with self.assertRaises(app.Stop):
            app.answers(doc, key + b"\n")

    def test_ambiguous_json_rejected(self):
        with self.assertRaises(app.Stop):
            app.decode(b'{"expected":1,"expected":2}')


class RevisionTests(unittest.TestCase):
    def test_new_checkout_still_reads_only_the_two_original_commits(self):
        expected = {
            "J09": "341b2378c7295a762471cb909b1dd279cb037bb2",
            "J09A": "39ee32d1ba2fbde71b808ea437d0dbabbcaecd79",
        }
        refs = {commit + "^{commit}": commit for commit in expected.values()}

        def history(command, option, arg):
            if command == "rev-parse":
                self.assertEqual(option, "--verify")
                return refs[arg].encode("ascii")
            self.assertEqual((command, option), ("cat-file", "blob"))
            return arg.encode("ascii")

        with patch.object(app, "git", side_effect=history), \
                patch.object(app, "load_engine", side_effect=lambda name, source: source), \
                patch.object(Path, "read_bytes", side_effect=AssertionError("checkout read")):
            engines, commits = app.versions()
        self.assertEqual(commits, expected)
        for name, commit in commits.items():
            self.assertEqual(engines[name], {
                m: f"{commit}:backend/{m}.py".encode("ascii") for m in app.MODULES})

    def test_no_fallback_when_git_resolves_another_revision(self):
        with patch.object(app, "git", return_value=b"f"*40):
            with self.assertRaisesRegex(app.Stop, "Identifiant Git inattendu"):
                app.versions()

    def test_content_of_both_commits_must_match_the_original_pins(self):
        for version in ("J09", "J09A"):
            with self.subTest(version=version), self.assertRaisesRegex(app.Stop, version):
                app.load_engine(version, {m: b"raise AssertionError" for m in app.MODULES})


class PredictionTests(unittest.TestCase):
    def setUp(self):
        self.case = fixture()[0]["cases"][0]
        self.engine = Mock()

    def test_positions_retained_without_answers_or_category(self):
        self.engine.rank_text.return_value = [SimpleNamespace(label=x) for x in ("5", "1", "3")]
        self.assertEqual(app.predict(self.engine, self.case, "test"), ("ok", "", [5, 1, 3]))
        args, kwargs = self.engine.rank_text.call_args
        self.assertEqual(args[0], self.case["query"])
        self.assertEqual(list(args[1].values()), self.case["candidates"])
        self.assertEqual(kwargs, {"api_key": "test"})

    def test_valid_empty(self):
        self.engine.rank_text.return_value = []
        self.assertEqual(app.predict(self.engine, self.case, "test"), ("ok", "", []))

    def test_invalid_ranks(self):
        for labels in (["2", "2"], ["6"], ["0"]):
            self.engine.rank_text.return_value = [SimpleNamespace(label=x) for x in labels]
            self.assertEqual(app.predict(self.engine, self.case, "test")[0], "invalid")

    def test_classify_known_failures(self):
        for codes, status in ((app.INVALID, "invalid"), (app.BLOCKED, "blocked"),
                              (["gemini_http_503", "gemini_http_429"], "error")):
            for code in codes:
                self.engine.rank_text.side_effect = ValueError(code)
                self.assertEqual(app.predict(self.engine, self.case, "test"), (status, code, []))

    def test_no_arbitrary_exception_text(self):
        self.engine.rank_text.side_effect = ConnectionError("private_message")
        self.assertEqual(app.predict(self.engine, self.case, "test"), ("error", "unexpected_failure", []))

    def test_timeout_is_not_empty(self):
        self.engine.rank_text.side_effect = TimeoutError()
        self.assertEqual(app.predict(self.engine, self.case, "test"), ("error", "timeout", []))


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.out = self.folder / "results"
        self.public = self.folder / "cases.json"
        self.private = self.folder / "answers.json"
        self.sample, self.key = fixture()
        self.public.write_bytes(encode(self.sample))
        self.initial = ["--live", "--cases", str(self.public)]
        self.bilan = ["--report", "--answers", str(self.private)]
        self.engines = {v: Mock() for v in app.PINS}
        for engine in self.engines.values():
            engine.rank_text.return_value = []
        self.commits = {"J09": "a"*40, "J09A": "b"*40}
        self.stdout = io.StringIO()
        for ctx in (patch.object(app, "OUT", self.out), patch.object(app, "PAUSE", 0),
                    patch.object(app, "versions", return_value=(self.engines, self.commits)),
                    patch.object(app, "secret", return_value="private-test-key")):
            ctx.start()
            self.addCleanup(ctx.stop)
        capture = contextlib.redirect_stdout(self.stdout)
        capture.__enter__()
        self.addCleanup(capture.__exit__, None, None, None)

    def test_offline_default(self):
        self.assertEqual(app.main([]), 0)
        self.assertEqual(app.main(["--cases", str(self.public)]), 0)
        app.secret.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_order_and_separate_outputs(self):
        with patch.object(app, "predict", wraps=app.predict) as record:
            app.main(self.initial)
        a, b = self.engines.values()
        self.assertEqual([c.args[0] for c in record.call_args_list], [a, b, b, a])
        for version in self.engines:
            raw = app.runfile(version).read_bytes()
            self.assertEqual(app.decode(raw)["version"], version)
            for field in (b"private-test-key", b"candidates", b"query", b"expected", b"nonce"):
                self.assertNotIn(field, raw)
        self.assertNotIn("private-test-key", self.stdout.getvalue())
        self.assertTrue((self.out / "locked.json").exists())

    def test_partial_run_does_not_read_answers(self):
        app.main(self.initial + ["--limit", "2"])
        with patch.object(app, "answers", side_effect=AssertionError):
            with self.assertRaisesRegex(app.Stop, "non figees"):
                app.main(self.bilan)
        self.assertFalse((self.out / "locked.json").exists())
        self.assertFalse((self.out / "J09B-110.csv").exists())

    def test_interruption_then_resume(self):
        self.engines["J09A"].rank_text.side_effect = [KeyboardInterrupt(), [], []]
        with self.assertRaises(KeyboardInterrupt):
            app.main(self.initial)
        self.assertEqual(app.main(["--live"]), 0)
        self.assertEqual(self.engines["J09"].rank_text.call_count, 2)
        self.assertEqual(self.engines["J09A"].rank_text.call_count, 3)

    def test_service_pause_does_not_repeat_completed_calls(self):
        self.engines["J09A"].rank_text.side_effect = [ConnectionError("gemini_http_503"), [], []]
        self.assertEqual(app.main(self.initial), 2)
        self.public.unlink()
        self.assertEqual(app.main(["--live"]), 0)
        rows = app.decode(app.read(app.runfile("J09A")))["history"]["B001"]
        self.assertEqual([r["status"] for r in rows], ["error", "ok"])
        self.assertEqual(self.engines["J09"].rank_text.call_count, 2)

    def test_rejections_and_blocks_are_terminal(self):
        self.engines["J09"].rank_text.side_effect = [ValueError("invalid_evidence"), ValueError("no_query_text")]
        self.assertEqual(app.main(self.initial), 0)
        with self.assertRaises(app.Stop):
            app.main(["--live"])
        self.assertEqual(self.engines["J09"].rank_text.call_count, 2)

    def test_mixed_modes_refused(self):
        with self.assertRaises(app.Stop):
            app.main(self.initial + ["--answers", str(self.private)])
        app.secret.assert_not_called()

    def test_modified_order_cannot_replace_sample(self):
        app.main(self.initial + ["--limit", "1"])
        self.sample["cases"][1]["candidates"].reverse()
        self.public.write_bytes(encode(self.sample))
        with self.assertRaises(app.Stop):
            app.main(self.initial)
        self.assertNotEqual(self.public.read_bytes(), (self.out / "cases.json").read_bytes())

    def test_version_switch_refused(self):
        app.main(self.initial + ["--limit", "1"])
        self.commits["J09A"] = "c"*40
        with self.assertRaises(app.Stop):
            app.main(["--live"])

    def test_partial_freeze_requires_both_versions(self):
        app.main(self.initial + ["--limit", "1"])
        with self.assertRaises(app.Stop):
            app.main(["--seal-partial", "quota"])

    def test_label_reveal_after_partial_freeze_disables_live(self):
        app.main(self.initial + ["--limit", "2"])
        app.main(["--seal-partial", "quota"])
        self.private.write_bytes(self.key)
        self.assertEqual(app.main(self.bilan), 0)
        self.assertIn("not_run", (self.out / "J09B-110.csv").read_text(encoding="utf-8-sig"))
        with self.assertRaises(app.Stop):
            app.main(["--live"])

    def test_reproducible_offline_report_preserves_team_notes(self):
        app.main(self.initial)
        self.private.write_bytes(self.key)
        app.secret.reset_mock()
        self.assertEqual(app.main(self.bilan), 0)
        self.assertEqual(app.main(self.bilan), 0)
        app.secret.assert_not_called()
        report = self.out / "J09B-110.md"
        report.write_text("team decision", encoding="utf-8")
        with self.assertRaises(app.Stop):
            app.main(self.bilan)
        self.assertEqual(report.read_text(encoding="utf-8"), "team decision")

    def test_changed_rankings_detected(self):
        app.main(self.initial)
        self.private.write_bytes(self.key)
        with app.runfile("J09A").open("ab") as stream:
            stream.write(b" ")
        with self.assertRaises(app.Stop):
            app.main(self.bilan)
