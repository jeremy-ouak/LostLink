"""US08 / J08. Test the public projection without FastAPI, a database or a key."""
from copy import deepcopy
import json
from unittest import TestCase
from uuid import UUID

from matching_reasons import reason_response


LOSS = UUID("88888888-8888-4888-8888-888888888888")
OTHER = "99999999-9999-4999-8999-999999999999"
BAG = {"report_type": "found", "category_code": "bags"}
SAFE_BAG = dict(BAG, reason_he="שני הדיווחים שייכים לקטגוריית תיקים.")


def approved(category="bags"):
    return {"loss_id": str(LOSS), "loss_category": category,
            "summaries": [{"report_type": "found", "category_code": category}]}


class MatchingReasonTests(TestCase):
    def test_owner_before_grant_and_after_revocation(self):
        row = approved()
        without = dict(row, summaries=[])
        self.assertEqual([reason_response(reply, LOSS) for reply in (without, row, without)],
                         [{"suggestions": []}, {"suggestions": [SAFE_BAG]}, {"suggestions": []}])

    def test_only_approved_category_sentences(self):
        for code, label in (("bags", "תיקים"), ("keys", "מפתחות"), ("electronics", "אלקטרוניקה")):
            with self.subTest(code=code):
                self.assertEqual(reason_response(approved(code), LOSS), {"suggestions": [{
                    "report_type": "found", "category_code": code,
                    "reason_he": f"שני הדיווחים שייכים לקטגוריית {label}."}]})

    def test_no_model_text_clues_or_identifiers(self):
        data = approved()
        extras = dict(owner_id=OTHER, report_id=OTHER, photo_id=OTHER, private_clues="secret",
                      location_label="secret", description="secret", email="private@example.invalid",
                      reason_he="secret", evidence=["secret"], raw_model_output="secret",
                      grant_access=True, contact="secret", chat_url="secret", confidence=1)
        data.update(extras)
        data["summaries"][0].update(extras)
        before = deepcopy(data)
        public = reason_response(data, LOSS)
        self.assertEqual(data, before)
        self.assertEqual(public, {"suggestions": [SAFE_BAG]})
        for forbidden in (str(LOSS), OTHER, "secret", "example.invalid"):
            self.assertNotIn(forbidden, json.dumps(public))

    def test_two_distinct_grants_have_no_linking_identifier(self):
        row = approved()
        row["summaries"].append(dict(BAG))
        cards = reason_response(row, LOSS)["suggestions"]
        self.assertEqual(cards, [SAFE_BAG, SAFE_BAG])
        self.assertIsNot(cards[0], cards[1])

    def test_unknown_code_is_never_rendered(self):
        for code in ("books", "Bags", "bags ", "bags\u200f", "bags\n", "<b>secret</b>"):
            self.assertEqual(reason_response(approved(code), LOSS), {"suggestions": []})

    def test_no_reason_without_an_approved_row(self):
        for code in ("bags", "keys", "electronics"):
            data = dict(approved(code), summaries=[], suggested=True, reason_he="secret")
            self.assertEqual(reason_response(data, LOSS), {"suggestions": []})

    def test_rpc_must_bind_the_requested_loss(self):
        for value in (None, {}, [], "secret", dict(approved(), loss_id=OTHER)):
            with self.assertRaisesRegex(ValueError, "^invalid_loss$"):
                reason_response(value, LOSS)

    def test_same_category_is_required(self):
        with self.assertRaisesRegex(ValueError, "^invalid_pair$"):
            reason_response(dict(approved(), loss_category="keys"), LOSS)

    def test_missing_or_invalid_loss_category(self):
        for value in (None, 1, False, [], {}, ""):
            with self.assertRaisesRegex(ValueError, "^invalid_summaries$"):
                reason_response(dict(approved(), loss_category=value), LOSS)

    def test_reject_non_list(self):
        for value in (None, 0, {"summaries": []}, "[]"):
            with self.assertRaisesRegex(ValueError, "^invalid_summaries$"):
                reason_response(dict(approved(), summaries=value), LOSS)

    def test_bad_second_row_rejects_the_whole_result(self):
        for bad in (None, True, {}, "secret", [], {"category_code": "bags"},
                    dict(BAG, report_type="lost"), dict(BAG, category_code=["bags"]),
                    dict(BAG, category_code="keys"), dict(BAG, category_code="bags\n")):
            with self.assertRaisesRegex(ValueError, "^invalid_pair$"):
                reason_response(dict(approved(), summaries=[BAG, bad]), LOSS)

    def test_existing_summary_response_is_not_sufficient(self):
        # Migration 004 alone does not prove a positive comparison at current versions.
        with self.assertRaisesRegex(ValueError, "^invalid_summaries$"):
            reason_response({"loss_id": str(LOSS), "summaries": [BAG]}, LOSS)
