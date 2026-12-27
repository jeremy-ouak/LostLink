"""US08 / J07. Offline flow tests with the real US08 engine and fictional DEV data.

The default caller simulates the US10 boundary. Use check_matching_worker.py
to run the same cases through report_jobs.cycle after integration. Only the
separate SQL test checks persistence, report owners and lease handling.
"""
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from uuid import UUID

import matching_engine as engine
import matching_gemini as gemini

DEV = Path(__file__).parent / "fixtures/text_matching/cases.json"
CASES = {row["case_id"]: row for row in json.loads(DEV.read_text(encoding="utf-8"))}


def report(case, kind, number, version=1):
    """Worker input after claim_job has selected eligible rows from two accounts."""
    return {"id": str(UUID(int=number)), "v": version, "kind": kind,
            "text": CASES[case][kind]}


def claim(source, *candidates, attempt=1):
    # Only the subject has kind and lease in the worker contract.
    return dict(source, lease=str(UUID(int=1000 + attempt)), candidates=[
        {field: row[field] for field in ("id", "v", "text")} for row in candidates
    ])


def simulated_cycle(job, module):
    """Return what would be sent to finish_job. No writes, timers or retry loop."""
    choices = {f"c{i}": item for i, item in enumerate(job["candidates"])}
    if not choices:
        return "ok", []
    try:
        seen = set()
        for item in choices.values():
            loss, find = (job, item) if job["kind"] == "lost" else (item, job)
            key = module.pair_key(loss["id"], loss["v"], find["id"], find["v"])
            if key in seen:
                raise ValueError("duplicate_pair")
            seen.add(key)
        labels = module.compare_text(job["text"], {k: r["text"] for k, r in choices.items()})
    except (TimeoutError, ConnectionError):
        return "retry", []
    except ValueError:
        return "failed", []
    return "ok", [{"id": r["id"], "v": r["v"], "hit": k in labels}
                  for k, r in choices.items()]


def reply(*matches):
    """Fixture at the HTTP boundary. Encoding, decoding and validation stay real."""
    answer = json.dumps({"matches": list(matches)})
    row = {"finishReason": "STOP", "content": {"parts": [{"text": answer}]}}
    return 200, json.dumps({"candidates": [row]}).encode()


BAG = {"label": "c0", "evidence": ["רוכסן צבע לימון", "רוכסן צהוב"]}
REMOTE = {"label": "c0", "evidence": ["שלושה כפתורים", "שלושה לחצנים"]}


class MatchingFlowTests(unittest.TestCase):
    cycle = staticmethod(simulated_cycle)

    def setUp(self):
        self.loss = report("DEV-007", "lost", 1)
        self.find = report("DEV-007", "found", 2)
        self.job = claim(self.find, self.loss)
        # Do not read a developer's key or make real HTTP requests.
        self.replace(patch.dict("os.environ", {"GEMINI_API_KEY": "j07-offline"}, clear=True))
        self.replace(patch("http.client.HTTPSConnection", side_effect=AssertionError("offline")))
        self.exchange = self.replace(patch.object(gemini, "_exchange"))
        self.key = self.replace(patch.object(engine, "pair_key", wraps=engine.pair_key))

    def replace(self, replacement):
        value = replacement.start()
        self.addCleanup(replacement.stop)
        return value

    def sent(self):
        body = json.loads(self.exchange.call_args.args[1])
        return json.loads(body["contents"][0]["parts"][0]["text"])

    def check_order(self, first, second, hit):
        self.exchange.return_value = reply(hit)
        self.assertEqual(self.cycle(claim(first), engine), ("ok", []))
        self.exchange.assert_not_called()
        self.key.assert_not_called()
        self.assertEqual(self.cycle(claim(second, first), engine),
                         ("ok", [{"id": first["id"], "v": first["v"], "hit": True}]))
        self.exchange.assert_called_once()
        loss, find = (first, second) if first["kind"] == "lost" else (second, first)
        self.key.assert_called_once_with(loss["id"], loss["v"], find["id"], find["v"])
        self.assertEqual(set(self.sent()["candidates"]), {"c0"})

    def test_loss_then_find(self):
        self.check_order(self.loss, self.find, BAG)

    def test_find_then_loss_with_different_reports(self):
        self.check_order(report("DEV-006", "found", 3), report("DEV-006", "lost", 4), REMOTE)

    def test_negative_pair_is_different_from_no_candidates(self):
        loss = report("DEV-005", "lost", 5)
        find = report("DEV-005", "found", 6)
        self.exchange.return_value = reply()
        self.assertEqual(self.cycle(claim(loss, find), engine),
                         ("ok", [{"id": find["id"], "v": 1, "hit": False}]))
        self.exchange.assert_called_once()

    def test_second_label_maps_back_to_the_right_report_and_version(self):
        other = report("DEV-009", "lost", 7, version=4)
        chosen = dict(self.loss, v=9)
        self.exchange.return_value = reply(dict(BAG, label="c1"))
        self.assertEqual(self.cycle(claim(self.find, other, chosen), engine), ("ok", [
            {"id": other["id"], "v": 4, "hit": False},
            {"id": chosen["id"], "v": 9, "hit": True},
        ]))
        self.exchange.assert_called_once()

    def test_temporary_failure_then_same_pair_with_new_lease(self):
        self.exchange.side_effect = [(503, b""), reply(BAG)]
        self.assertEqual(self.cycle(self.job, engine), ("retry", []))
        self.exchange.assert_called_once()
        again = claim(self.find, self.loss, attempt=2)
        self.assertNotEqual(self.job["lease"], again["lease"])
        self.assertEqual(self.cycle(again, engine),
                         ("ok", [{"id": self.loss["id"], "v": 1, "hit": True}]))
        self.assertEqual(self.exchange.call_count, 2)
        self.assertEqual(self.key.call_count, 2)
        self.assertEqual(self.key.call_args_list[0], self.key.call_args_list[1])

    def test_timeout_leaves_no_decision(self):
        self.exchange.side_effect = TimeoutError()
        self.assertEqual(self.cycle(self.job, engine), ("retry", []))
        self.exchange.assert_called_once()

    def test_foreign_label_does_not_persist_a_partial_hit(self):
        self.exchange.return_value = reply(BAG, dict(BAG, label="c99"))
        self.assertEqual(self.cycle(self.job, engine), ("failed", []))
        self.exchange.assert_called_once()

    def test_unreadable_answer_is_not_a_negative_pair(self):
        self.exchange.return_value = 200, b"{"
        self.assertEqual(self.cycle(self.job, engine), ("failed", []))
        self.exchange.assert_called_once()

    def test_duplicate_candidate_never_reaches_the_provider(self):
        self.assertEqual(self.cycle(claim(self.find, self.loss, self.loss), engine),
                         ("failed", []))
        self.exchange.assert_not_called()

    def test_unusable_text_is_not_recorded_as_a_miss(self):
        bad = dict(self.loss, text="contact 000-0000")
        self.assertEqual(self.cycle(claim(self.find, bad), engine), ("failed", []))
        self.exchange.assert_not_called()

    def test_private_values_and_lease_stay_on_server(self):
        source = dict(self.find, text=self.find["text"] + " רמז פרטי סגול")
        item = dict(self.loss, text=self.loss["text"] + " contact demo@example.invalid")
        self.exchange.return_value = reply(BAG)
        self.assertEqual(self.cycle(claim(source, item), engine),
                         ("ok", [{"id": item["id"], "v": 1, "hit": True}]))
        self.assertEqual(self.sent(), {
            "query": "תרמיל כהה רוכסן צבע לימון שמאל תא בד רשת",
            "candidates": {"c0": "תיק גב שחור עם רוכסן צהוב כיס רשת צד שמאל"},
        })


if __name__ == "__main__":
    unittest.main()
