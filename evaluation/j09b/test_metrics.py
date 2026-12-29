"""Synthetic AB#110 report tests. No engine, saved answers or network needed."""

import csv
from io import StringIO
import unittest

from metrics import render


_TIME = "2026-12-29T12:10:20+00:00"
_META = dict(at=_TIME, commits={"J09": "a"*40, "J09A": "b"*40},
             engines={"J09": "c"*12, "J09A": "d"*12}, dataset="e"*64,
             model="test-model", partial=False, note="")


def _result(*ranking, status="ok", reason=""):
    return dict(status=status, ranking=list(ranking), reason=reason, ms=0, at=_TIME)


def _report(targets, old, new, **meta):
    cases = [dict(id=f"B{i:03}", category="keys", query="NEVER_PRINT",
                  candidates=["PRIVATE"] * 5) for i in range(1, len(targets) + 1)]

    def by_case(values):
        return {c["id"]: value for c, value in zip(cases, values) if value is not None}

    runs = {"J09": by_case(old), "J09A": by_case(new)}
    csv_text, md = render(cases, by_case(targets), runs, {**_META, **meta})
    return list(csv.DictReader(StringIO(csv_text))), md


class MetricsTests(unittest.TestCase):
    def test_position_is_not_rank_and_fourth_is_a_miss(self):
        rows, md = _report([5], [_result(2, 1, 4, 5)], [_result(2, 1, 5)])
        row = rows[0]
        self.assertEqual((row["J09_rank"], row["J09A_rank"]), ("4", "3"))
        self.assertEqual((row["J09_top3"], row["J09A_top3"]), ("false", "true"))
        self.assertEqual(row["J09_outcome"], "below_top3")
        self.assertEqual(row["comparison"], "win")
        self.assertIn("| J09A | 1 | 1/1 | — |", md)

    def test_empty_decisions_and_multiple_suggestions(self):
        rows, md = _report([3, 0, 0], [_result(), _result(1, 2, 3), _result()],
                           [_result(), _result(), _result(4, 5)])
        self.assertEqual([r["comparison"] for r in rows], ["both_wrong", "win", "regression"])
        self.assertEqual(rows[0]["J09_outcome"], "missed")
        self.assertEqual(rows[1]["J09A_outcome"], "correct_empty")
        self.assertEqual(rows[1]["J09_false_alarm"], "true")
        self.assertEqual(rows[1]["J09_top3"], "")
        self.assertIn("| J09 | 3 | 0/1 | 1/2 |", md)

    def test_common_denominators_exclude_one_sided_decisions(self):
        rows, md = _report([1, 2, 0, 0, 0], [_result(1), _result(), _result(), None,
                            _result(status="error", reason="gemini_http_503")],
                           [_result(1), _result(status="invalid", reason="invalid_evidence"),
                            _result(2), _result(), _result(status="blocked")], partial=True, note="quota")
        self.assertEqual([r["comparison"] for r in rows],
                         ["both_correct", "unpaired", "regression", "unpaired", "unpaired"])
        self.assertEqual(rows[3]["J09_status"], "not_run")
        self.assertEqual(rows[4]["J09A_false_alarm"], "")
        self.assertIn("| J09 | 3 | 1/2 | 0/1 |", md)
        self.assertIn("| J09A | 3 | 1/1 | 1/2 |", md)
        self.assertIn("| J09 | 2 | 1/1 | 0/1 |", md)
        self.assertIn("| J09A | 2 | 1/1 | 1/1 |", md)
        self.assertIn("| J09A | 1 | 1 | 1 | 0 | 0 | 2 |", md)
        self.assertIn("מגבלת המכסה", md)

    def test_no_decisions_does_not_mean_zero_false_alarms(self):
        rows, md = _report([0], [], [])
        self.assertEqual(rows[0]["partial"], "True")
        self.assertEqual(rows[0]["J09_ms"], "")
        self.assertIn("| J09 | 0 | — | — |", md)
        self.assertNotIn("0/0", md)

    def test_provenance_and_privacy(self):
        rows, md = _report([0], [_result()], [_result()])
        for text in (md, str(rows)):
            for token in (_TIME, _META["dataset"], _META["commits"]["J09"], _META["engines"]["J09A"]):
                self.assertIn(token, text)
            self.assertNotIn("NEVER_PRINT", text)
            self.assertNotIn("PRIVATE", text)
        self.assertIn("F03", md)
        self.assertIn("החלטת הצוות", md)
        self.assertEqual(rows[0]["J09_ms"], "0")

    def test_invalid_rankings_and_unsafe_details_are_rejected(self):
        for bad in (_result(1, 1), _result(0), _result(True), _result(6), _result(status="other"),
                    _result(1, status="invalid"), _result(reason="=PRIVATE")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                _report([1], [bad], [_result(1)])

    def test_invalid_expected_position_is_rejected(self):
        for target in (-1, 6, False, None):
            with self.subTest(target=target), self.assertRaises(ValueError):
                _report([target], [_result()], [_result()])
