"""Run with python -m unittest discover -s worker after installing worker/requirements.txt."""
import unittest
from unittest.mock import Mock
from report_jobs import compare, cycle

JOB = {"id": "private-loss", "v": 2, "text": "תיק כתום", "kind": "lost", "lease": "test-token",
       "candidates": [{"id": "private-find", "v": 3, "text": "נמצא תיק", "private_clues": "private"}]}


class Contract(unittest.TestCase):
    def setUp(self):
        self.module = Mock()
        self.module.pair_key.side_effect = lambda *key: key
        self.module.compare_text.return_value = ["c0"]

    def test_only_text_and_temporary_labels(self):
        self.assertEqual(compare(JOB, self.module), [{"id": "private-find", "v": 3, "hit": True}])
        self.module.compare_text.assert_called_once_with("תיק כתום", {"c0": "נמצא תיק"})
        self.module.pair_key.assert_called_once_with("private-loss", 2, "private-find", 3)

    def test_reverse_order(self):
        query = dict(JOB["candidates"][0], kind="found", candidates=[JOB])
        compare(query, self.module)
        self.module.pair_key.assert_called_once_with("private-loss", 2, "private-find", 3)

    def test_skip_empty_and_fail_wrong_key(self):
        self.assertEqual(compare(dict(JOB, candidates=[]), self.module), [])
        self.module.pair_key.side_effect = lambda *key: tuple(reversed(key))
        with self.assertRaises(ValueError):
            compare(JOB, self.module)
        self.module.compare_text.assert_not_called()

    def test_unknown_repeated_unreadable(self):
        for result in (None, {}, [None], ["unseen"], ["c0", "c0"], [["c0"]], "c0"):
            self.module.compare_text.return_value = result
            with self.assertRaises(ValueError):
                compare(JOB, self.module)
        self.module.compare_text.return_value = []
        self.assertFalse(compare(JOB, self.module)[0]["hit"])

    def test_outages(self):
        for exc, outcome in [(TimeoutError(), "retry"), (ConnectionError(), "retry"), (ValueError(), "failed")]:
            db = Mock()
            db.execute.return_value.fetchone.side_effect = [(JOB,), (outcome,)]
            self.module.compare_text.side_effect = exc
            self.assertEqual(cycle(db, self.module), outcome)
            params = db.execute.call_args.args[1]
            self.assertEqual(params[3], outcome)
            self.assertEqual(list(params[4].obj), [])


if __name__ == "__main__":
    unittest.main()
