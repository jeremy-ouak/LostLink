"""J03 isolated tests. Fictional backend rows, no network or production data."""
from copy import deepcopy
import json
import unittest
from uuid import UUID

from matching_filter import prepare_comparison
from matching_text import object_description


def uid(n):
    return str(UUID(int=0xAB00 + n))


def report(n, kind="found", **changes):
    row = dict(id=uid(n), owner_id=uid(100 + n), report_type=kind, status="pending_match",
               category_code="bags", match_status="pending",
               description="תיק גב שחור עם שני כיסים" if kind == "lost" else "תרמיל כהה עם זוג כיסים")
    row.update(changes)
    return row


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.lost, self.found = report(1, "lost"), report(2)

    def test_both_orders_and_all_active_combinations(self):
        for a, b in ((self.lost, self.found), (self.found, self.lost)):
            for left in ("pending_match", "searching"):
                for right in ("pending_match", "searching"):
                    with self.subTest(kind=a["report_type"], left=left, right=right):
                        result = prepare_comparison(dict(a, status=left), [dict(b, status=right)])
                        self.assertEqual(result.status, "ready")
                        self.assertEqual(result.payload["query"]["description"], a["description"])
                        candidate, = result.payload["candidates"]
                        self.assertEqual(candidate["description"], b["description"])
                        self.assertEqual(result.candidate_ids, {candidate["token"]: b["id"]})

    def test_inactive_or_unknown_status_on_either_side(self):
        for status in ("cancelled", "returned", "awaiting_return", "pending", "other", None):
            with self.subTest(status=status):
                source = prepare_comparison(dict(self.lost, status=status), [self.found])
                self.assertIsNone(source.payload)
                self.assertEqual(source.status, "inactive")
                other = prepare_comparison(self.lost, [dict(self.found, status=status)])
                self.assertEqual(other.skipped, {0: "inactive"})
                self.assertIsNone(other.payload)

    def test_missing_status_does_not_fall_back_to_queue_status(self):
        self.lost.pop("status")
        self.lost["match_status"] = "searching"
        self.assertEqual(prepare_comparison(self.lost, [self.found]).status, "inactive")

    def test_same_account_even_with_an_alternate_uuid_spelling(self):
        self.found["owner_id"] = self.lost["owner_id"].upper()
        result = prepare_comparison(self.lost, [self.found])
        self.assertEqual(result.skipped, {0: "same_owner"})
        self.assertIsNone(result.payload)

    def test_uuid_objects_from_database(self):
        self.lost["owner_id"] = UUID(self.lost["owner_id"])
        self.found["id"] = UUID(self.found["id"])
        result = prepare_comparison(self.lost, [self.found])
        self.assertEqual(list(result.candidate_ids.values()), [uid(2)])

    def test_incomplete_rows_fail_closed(self):
        for field in ("id", "owner_id"):
            for bad in ("", None, "not-an-id"):
                with self.subTest(field=field, bad=bad):
                    left = dict(self.lost, **{field: bad})
                    right = dict(self.found, **{field: bad})
                    self.assertEqual(prepare_comparison(left, [self.found]).status, "invalid_identity")
                    self.assertEqual(prepare_comparison(self.lost, [right]).skipped, {0: "invalid_identity"})
        self.assertEqual(prepare_comparison(self.lost, [None]).skipped, {0: "invalid_identity"})

    def test_wrong_report_types(self):
        for source in (self.lost, self.found):
            other = report(4, source["report_type"])
            self.assertEqual(prepare_comparison(source, [other]).skipped, {0: "wrong_type"})
        self.assertEqual(prepare_comparison(report(3, "other"), []).status, "wrong_type")

    def test_no_candidates_means_no_request(self):
        result = prepare_comparison(self.lost, [])
        self.assertEqual(result.status, "no_candidates")
        self.assertIsNone(result.payload)
        self.assertEqual(result.candidate_ids, {})

    def test_skip_photo_only_without_changing_report(self):
        photo = report(3, description=None, photo_id=uid(6))
        before = deepcopy(photo)
        self.assertEqual(prepare_comparison(photo, [self.lost]).status, "no_text")
        result = prepare_comparison(self.lost, [photo, self.found])
        self.assertEqual(result.skipped, {0: "no_text"})
        self.assertEqual(list(result.candidate_ids.values()), [self.found["id"]])
        self.assertEqual(photo, before)

    def test_mixed_batch_filters_and_preserves_inputs(self):
        rows = [self.lost, self.found, report(3, status="returned"), dict(self.found),
                report(4, description=" "), report(5, owner_id=self.lost["owner_id"]), report(6)]
        before = deepcopy(rows)
        result = prepare_comparison(self.lost, iter(rows))
        self.assertEqual(result.skipped, {0: "duplicate", 2: "inactive", 3: "duplicate",
                                          4: "no_text", 5: "same_owner"})
        self.assertEqual(list(result.candidate_ids.values()), [uid(2), uid(6)])
        self.assertEqual(rows, before)

    def test_distinct_scoped_tokens(self):
        first = prepare_comparison(self.lost, [self.found, report(3)])
        second = prepare_comparison(self.lost, [self.found, report(3)])
        self.assertEqual(len(first.candidate_ids), 2)
        self.assertNotIn(first.payload["query"]["token"], first.candidate_ids)
        self.assertTrue(set(first.candidate_ids).isdisjoint(second.candidate_ids))
        self.assertNotIn(uid(2), repr(first))


class PrivacyTests(unittest.TestCase):
    def test_exact_output_structure_and_no_private_columns(self):
        lost = report(1, "lost", description="איבדתי תיק גב שחור. דנה 050-000-0000",
                      owner_name="דנה", email="test@example.invalid", photo_id=uid(15),
                      extra={"unknown": "DO-NOT-SEND"})
        found = report(2, description="מצאתי תרמיל כהה ליד רחוב הבדיקה 18",
                       location_label="רחוב הבדיקה 18", location_kind="known",
                       photo="private.jpg", private_clues="תג נסתר", event_start="2026-12-22")
        result = prepare_comparison(lost, [found])
        data = result.payload
        self.assertEqual(set(data), {"query", "candidates"})
        query = data["query"]
        candidate, = data["candidates"]
        for item in (query, candidate):
            self.assertEqual(set(item), {"token", "description"})
            self.assertRegex(item["token"], r"^[0-9a-f]{16}-[01]$")
        self.assertEqual(query["description"], "תיק גב שחור")
        self.assertEqual(candidate["description"], "תרמיל כהה")
        encoded = json.dumps(data, ensure_ascii=False)
        for secret in (uid(1), uid(2), uid(101), uid(102), uid(15), "דנה", "תג נסתר",
                       "רחוב הבדיקה", "050-", "example.invalid", "DO-NOT-SEND", "private.jpg"):
            self.assertNotIn(secret, encoded)

    def test_contacts_and_original_ids_in_free_text(self):
        text = "תיק כחול ron@example.invalid 050 000 0000 https://example.invalid/תיק/לבן " + uid(5)
        self.assertEqual(object_description({"description": text}), "תיק כחול")

    def test_contact_only_or_empty_or_unrecognized(self):
        for value in ("", None, 15, "   ", "איבדתי משהו", "☎ 050-000-0000",
                      "טלפון 0520000000", "פרטי קשר אור לבן", "תיק " * 501):
            with self.subTest(value=str(value)[:20]):
                self.assertIsNone(object_description({"description": value}))

    def test_structured_values_repeated_in_description(self):
        row = report(5, description="תיק שחור אור כסוף כיס-צהוב",
                     owner_name="אור", location_label="כסוף", private_clues="כיס צהוב")
        self.assertEqual(object_description(row), "תיק שחור")

    def test_marked_private_tail_in_either_language(self):
        for label in ("רמז", "סימן זיהוי", "הסימן הסודי", "כתובת", "ברחוב", "שמי",
                      "שם", "מספר סידורי", "Private", "Contact", "location"):
            with self.subTest(label=label):
                text = "תיק אדום. " + label + ": כיס ירוק"
                self.assertEqual(object_description({"description": text}), "תיק אדום")

    def test_unicode_and_known_hebrew_variants(self):
        row = report(5, description="תִּיק שחור עם 2 כיסים ורוכסן צהוב.\u200f")
        self.assertEqual(object_description(row), "תיק שחור עם שני כיסים רוכסן צהוב")
        self.assertEqual(object_description(report(6, description="תרמיל ריצ׳רץ׳")),
                         "תרמיל רוכסן")

    def test_size_distinctions_survive(self):
        for text, unit in (("טאבלט 11 אינץ׳", "11in"), ("דיסק 128GB", "128GB"),
                           ("זיכרון נייד 64 ג׳יגה", "64GB")):
            self.assertIn(unit, object_description({"description": text}))

    def test_no_dangling_words_after_redaction(self):
        text = "מצאתי תיק גב עם רמז פרטי בצבע ירוק"
        self.assertEqual(object_description({"description": text}), "תיק גב")

    def test_unlabelled_sizes_and_device_codes_are_dropped(self):
        text = "מחשב 000123456 23GB 99000 1A2B-4455"
        self.assertEqual(object_description({"description": text}), "מחשב")

    def test_removed_text_cannot_become_a_request(self):
        source = report(1, "lost", description="תיק גב", private_clues="תיק גב")
        result = prepare_comparison(source, [report(2)])
        self.assertEqual(result.status, "no_text")
        self.assertIsNone(result.payload)


if __name__ == "__main__":
    unittest.main()
