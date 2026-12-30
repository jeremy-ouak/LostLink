"""US10 / J04 — invented IDs and explicit revisions, no network or database."""
import unittest
from uuid import UUID

from matching_key import PairKey, build_pair_key, pair_key


# The loss sorts AFTER the find. Sorting by UUID would give the wrong order.
A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
B = "11111111-1111-4111-8111-111111111111"
C = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"


class PairKeyTests(unittest.TestCase):
    def setUp(self):
        self.loss = {"id": A, "report_type": "lost", "match_version": 2}
        self.find = {"id": B, "report_type": "found", "match_version": 7}

    def test_worker_entry_point_and_sql_order(self):
        key = pair_key(loss_id=A, lv=2, found_id=B, fv=7)
        self.assertIsInstance(key, tuple)
        self.assertEqual(key, (A, 2, B, 7))
        self.assertEqual(key._fields, ("loss_id", "loss_version", "found_id", "found_version"))
        self.assertEqual(key, build_pair_key(self.find, self.loss))

    def test_worker_arguments_in_both_directions(self):
        # As in PR 8, only the subject carries a kind. Each candidate has id and v.
        for job, candidate in [
            ({"kind": "lost", "id": A, "v": 2}, {"id": B, "v": 7}),
            ({"kind": "found", "id": B, "v": 7}, {"id": A, "v": 2}),
        ]:
            with self.subTest(kind=job["kind"]):
                loss, find = (job, candidate) if job["kind"] == "lost" else (candidate, job)
                args = (loss["id"], loss["v"], find["id"], find["v"])
                self.assertEqual(pair_key(*args), args)
                self.assertEqual(pair_key(*args), (A, 2, B, 7))

    def test_worker_retries_and_new_versions(self):
        keys = [pair_key(A, 1, B, 1), pair_key(A, 1, B, 1),
                pair_key(A, 2, B, 1), pair_key(A, 1, B, 2)]
        self.assertEqual(len(set(keys)), 3)

    def test_bigint_boundaries(self):
        top = 2**63 - 1
        self.assertEqual(pair_key(A, 1, B, top), (A, 1, B, top))
        self.assertEqual(pair_key(A, top, B, 1), (A, top, B, 1))

    def test_only_persisted_revision_used_on_report_rows(self):
        loss = dict(self.loss, version=5, v=9, attempts=2)
        self.assertEqual(build_pair_key(loss, self.find), (A, 2, B, 7))
        del loss["match_version"]
        with self.assertRaisesRegex(ValueError, "^invalid_report_version$"):
            build_pair_key(loss, self.find)

    def test_fixed_field_order(self):
        key = build_pair_key(self.loss, self.find)
        self.assertIsInstance(key, PairKey)
        self.assertEqual(tuple(key), (A, 2, B, 7))

    def test_reverse_arrival_keeps_each_version_with_its_report(self):
        self.assertEqual(build_pair_key(self.find, self.loss), (A, 2, B, 7))

    def test_retry_with_new_queue_state_and_tokens(self):
        first = build_pair_key(self.loss, self.find)
        retry = build_pair_key(dict(self.find, token="new", match_status="processing"),
                               dict(self.loss, attempt=3, status="searching"))
        self.assertEqual(first, retry)

    def test_changed_loss_only(self):
        self.assertEqual(build_pair_key(dict(self.loss, match_version=3), self.find), (A, 3, B, 7))

    def test_changed_find_only(self):
        self.assertEqual(build_pair_key(dict(self.find, match_version=8), self.loss), (A, 2, B, 8))

    def test_both_revisions_change(self):
        self.assertEqual(build_pair_key(dict(self.find, match_version=8), dict(self.loss, match_version=3)),
                         (A, 3, B, 8))

    def test_equal_versions_but_different_report_ids(self):
        old = build_pair_key(self.loss, self.find)
        self.assertNotEqual(old, build_pair_key(dict(self.loss, id=C), self.find))
        self.assertNotEqual(old, build_pair_key(self.loss, dict(self.find, id=C)))

    def test_revisions_are_separate_components(self):
        key1 = build_pair_key(dict(self.loss, match_version=1), dict(self.find, match_version=23))
        key2 = build_pair_key(dict(self.loss, match_version=12), dict(self.find, match_version=3))
        self.assertNotEqual(key1, key2)

    def test_uuid_spellings_normalize(self):
        for value in (UUID(A), A.upper(), UUID(A).hex):
            with self.subTest(value=value):
                self.assertEqual(build_pair_key(dict(self.loss, id=value), self.find), (A, 2, B, 7))

    def test_input_unchanged_and_private_fields_not_in_key(self):
        loss = dict(self.loss, description="test-only", owner_id=C)
        found = dict(self.find, photo_id=C, private_clues="hidden", location_label="private")
        before = loss.copy(), found.copy()
        key = build_pair_key(found, loss)
        self.assertEqual((loss, found), before)
        self.assertEqual(tuple(key), (A, 2, B, 7))
        self.assertNotIn(A, repr(key))
        self.assertNotIn(B, str(key))

    def test_wrong_or_missing_type(self):
        for first, second in [(self.loss, dict(self.loss, id=C)),
                              (self.find, dict(self.find, id=C)),
                              (dict(self.loss, report_type="other"), self.find),
                              ({"id": A, "match_version": 2}, self.find)]:
            with self.assertRaisesRegex(ValueError, "^expected_lost_and_found$"):
                build_pair_key(first, second)

    def test_same_id_even_with_different_spelling_and_revision(self):
        with self.assertRaisesRegex(ValueError, "^same_report$"):
            build_pair_key(self.loss, dict(self.find, id=A.upper()))

    def test_missing_or_invalid_id(self):
        for value in (None, "", "not-a-uuid", 5, "a-" + A.replace("-", "")[1:]):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "^invalid_report_id$"):
                build_pair_key(dict(self.loss, id=value), self.find)
        del self.find["id"]
        with self.assertRaisesRegex(ValueError, "^invalid_report_id$"):
            build_pair_key(self.loss, self.find)

    def test_missing_version_has_no_default(self):
        del self.loss["match_version"]
        with self.assertRaisesRegex(ValueError, "^invalid_report_version$"):
            build_pair_key(self.find, self.loss)

    def test_invalid_revisions_rejected_for_either_side(self):
        for value in (None, 0, -1, False, True, 1.0, "2", [], {}, 2**63):
            with self.subTest(value=value):
                for left, right in [(dict(self.loss, match_version=value), self.find),
                                    (self.loss, dict(self.find, match_version=value))]:
                    with self.assertRaisesRegex(ValueError, "^invalid_report_version$"):
                        build_pair_key(left, right)

    def test_requires_two_rows(self):
        for first, second in [(None, self.find), (self.loss, []), ("A", "B")]:
            with self.assertRaisesRegex(ValueError, "^invalid_report$"):
                build_pair_key(first, second)


if __name__ == "__main__":
    unittest.main()
