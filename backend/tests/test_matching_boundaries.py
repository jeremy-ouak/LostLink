"""AB#109. Regression tests for the scope of negation and damage after filtering."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from matching_engine import compare_text
from matching_text import object_description
from matching_validation import validate_matches

DEV = Path(__file__).parent / "fixtures/text_matching/cases.json"
REMOTE = next(row for row in json.loads(DEV.read_text(encoding="utf-8"))
              if row["case_id"] == "DEV-006")


def clean(text, **fields):
    return object_description({"description": text, **fields})


def validate(left, right, x, y):
    return validate_matches([{"label": "c0", "evidence": [x, y]}],
                            clean(left), {"c0": clean(right)}, {"c0": "local"})


class Boundaries(unittest.TestCase):
    def test_damage_stays_with_its_component(self):
        for mark in (". ", "... ", "! ", "? ", ".\n"):
            self.assertEqual(clean("קלמר עם רוכסן שבור" + mark + "ידית ירוקה"),
                             "קלמר עם רוכסן שבור. ידית ירוקה")

    def test_no_separator_invented_inside_a_phrase(self):
        self.assertEqual(clean("תיק עם רוכסן שבור ופס ירוק"), "תיק עם רוכסן שבור פס ירוק")

    def test_absence_ends_before_the_next_attribute(self):
        self.assertEqual(clean("ארנק ללא רוכסן. פס ירוק"), "ארנק ללא רוכסן. פס ירוק")
        self.assertEqual(clean("שלט בלי ציור. מדבקה אדומה"), "שלט בלי ציור. מדבקה אדומה")

    def test_new_negative_statement_starts_a_phrase(self):
        self.assertEqual(clean("תיק עם כיס. נטול רוכסן"), "תיק עם כיס. ללא רוכסן")

    def test_missing_count_is_not_positive_evidence_in_either_order(self):
        a = "תיק עם שני כיסים"
        b = "תיק שחור. חסרים שני כיסים"
        self.assertEqual(clean(b), b)
        for left, right in ((a, b), (b, a)):
            with self.assertRaisesRegex(ValueError, "^invalid_evidence$"):
                validate(left, right, "שני כיסים", "שני כיסים")

    def test_missing_zip_does_not_negate_the_previous_pockets(self):
        a = "תיק עם שני כיסים"
        for ending in ("חסר רוכסן", "הרוכסן חסר", "חסרה ידית"):
            b = a + ". " + ending
            for left, right in ((a, b), (b, a)):
                self.assertEqual(len(validate(left, right, "שני כיסים", "שני כיסים")), 1)

    def test_missing_zip_still_conflicts_with_an_explicit_zip(self):
        a = "תיק עם שני כיסים ורוכסן"
        b = "תיק עם שני כיסים. חסר רוכסן"
        for left, right in ((a, b), (b, a)):
            with self.assertRaisesRegex(ValueError, "^invalid_evidence$"):
                validate(left, right, "שני כיסים", "שני כיסים")

    def test_number_cannot_use_a_unit_or_noun_in_the_next_sentence(self):
        self.assertEqual(clean("טאבלט 10.8in"), "טאבלט")
        self.assertEqual(clean("טאבלט סדוק 8. אינץ׳"), "טאבלט סדוק")
        self.assertEqual(clean("תיק 3. כיסים"), "תיק כיסים")

    def test_private_boundary_is_checked_before_sentence_processing(self):
        for private in ("רמז:", "כתובת:", "שם:", "secret contact:"):
            self.assertEqual(clean("שעון שבור. " + private + " פס כחול. כיס אדום"), "שעון שבור")
        self.assertEqual(clean("שעון שבור. פס כחול. מדבקה אדומה",
                               private_clues="פס כחול", owner_name="מדבקה אדומה"), "שעון שבור")

    def test_unusable_sentences_do_not_create_descriptions(self):
        self.assertIsNone(clean("... סדוק. פס כחול. ללא רוכסן."))
        self.assertEqual(clean("תיק שבור. https://example.org/כיס. ron@example.org"), "תיק שבור")
        self.assertEqual(clean("תיק שבור. ???. עם רמז סודי"), "תיק שבור")

    def test_reapplying_filter_is_stable_after_edits(self):
        for text in (REMOTE["lost"] + " פס כחול", REMOTE["found"] + " ללא פס",
                     "ארנק שבור. ידית ירוקה. ללא מדבקה. כיס רשת"):
            self.assertEqual(clean(clean(text)), clean(text))

    def test_before_period_is_a_complete_word(self):
        a, b = "ילקוט עם שני כיסים. ללא טלאי", "תרמיל עם זוג כיסים"
        for x in ("שני כיסים", "שני כיסים."):
            self.assertEqual(validate(a, b, x, "זוג כיסים")[0].evidence, (x, "זוג כיסים"))
        for x in ("שני כיסי", "שני כיסים ללא טלאי", "שני כיסים.."):
            with self.assertRaisesRegex(ValueError, "^invalid_evidence$"):
                validate(a, b, x, "זוג כיסים")

    def test_period_itself_is_not_a_shared_feature(self):
        text = "תיק. ללא רוכסן"
        with self.assertRaisesRegex(ValueError, "^invalid_evidence$"):
            validate(text, text, "תיק.", "תיק.")

    def test_cannot_hide_contradictory_capacity_before_period(self):
        with self.assertRaisesRegex(ValueError, "^invalid_evidence$"):
            validate("דיסק 32GB. ללא כבל. פס ירוק", "כונן 64GB עם פס ירוק", "פס ירוק", "פס ירוק")

    def test_cannot_hide_a_negated_component_before_period(self):
        with self.assertRaisesRegex(ValueError, "^invalid_evidence$"):
            validate("תיק בלי רוכסן. שני תאים", "תרמיל עם רוכסן ושני תאים", "שני תאים", "שני תאים")

    def test_same_component_is_checked_across_sentences(self):
        with self.assertRaisesRegex(ValueError, "^invalid_evidence$"):
            validate("קלמר עם שני תאים וידית שבורה. פס ירוק",
                     "קלמר עם שני תאים ופס כתום", "שני תאים", "שני תאים")

    def test_new_sentence_resets_scope_of_previous_component(self):
        with self.assertRaisesRegex(ValueError, "^invalid_evidence$"):
            validate("תיק בלי כיס. כחול עם שני תאים", "תרמיל אדום עם שני תאים",
                     "שני תאים", "שני תאים")

    def test_dev006_payload_and_decisions(self):
        # Positive evidence is supplied by the provider only. A genuine empty
        # response is valid and must remain empty even for the positive case.
        edited = REMOTE["lost"] + " פס כחול"
        left = "שלט רכב עם מפתח קפיצי שלושה כפתורים סמל כפתור אמצעי מחוק. פס כחול"
        right = "שלט של אוטו עם להב מתקפל נפתח לחיצה שלושה לחצנים רק אמצעי בלי ציור"
        with patch("matching_gemini.generate") as provider:
            provider.return_value = []
            self.assertEqual(compare_text(edited, {"local": REMOTE["found"]}), [])
            self.assertEqual(provider.call_args.args, (left, {"c0": right}))
            provider.return_value = [{"label": "c0", "evidence": ["שלושה כפתורים", "שלושה לחצנים"]}]
            self.assertEqual(compare_text(edited, {"local": REMOTE["found"]}), ["local"])
            with self.assertRaisesRegex(ValueError, "^invalid_evidence$"):
                compare_text(edited, {"local": REMOTE["found"] + " ללא פס"})
            self.assertEqual(provider.call_args.args, (left, {"c0": right + ". ללא פס"}))


if __name__ == "__main__":
    unittest.main()
