"""J09A. Synthetic Hebrew descriptions only. No calls to an external service."""
import json
from pathlib import Path
import unittest

from matching_text import object_description


def clean(text, **details):
    return object_description({"description": text, **details})


class HebrewTextTests(unittest.TestCase):
    def test_reviewed_item_names_and_spelling_variants(self):
        for raw, expected in (
            ("הקלמר הכתום", "קלמר כתום"),
            ("מצאתי אזניות קשת", "אוזניות קשת"),
            ("כונן חיצוני 512 ג׳יגה", "כונן חיצוני 512GB"),
            ("אבד מתאם טעינה", "מתאם טעינה"),
            ("המזודה עם הגלגלים", "מזוודה עם גלגלים"),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(clean(raw), expected)

    def test_only_reviewed_compounds_can_be_split(self):
        for raw in ("דיסק־און־קי", "דיסקאוןקי", "דיסק אוןקי"):
            self.assertEqual(clean(raw), "דיסק און קי")
        self.assertEqual(clean("מחזיקמפתחות אדום"), "מחזיק מפתחות אדום")
        self.assertIsNone(clean("טקסטתיק אדום"))
        self.assertIsNone(clean("תיקXYZ שחור"))

    def test_no_bag_in_a_veteran_or_a_prefix_chain(self):
        for raw in ("עובד ותיק", "עובדים ותיקים", "ובבתיק", "חברים ותיקים"):
            self.assertIsNone(clean(raw))

    def test_prefixed_and_exact_forms_preserve_meaning(self):
        self.assertEqual(clean("המחשב והמטען הלבן ובצד כבל"), "מחשב מטען לבן צד כבל")
        self.assertEqual(clean("השלט עם הלהב המתקפל"), "שלט עם להב מתקפל")
        self.assertEqual(clean("תיק ובחזית כיס"), "תיק חזית כיס")

    def test_negative_forms_survive(self):
        for raw, expected in (
            ("ילקוט שאין בו כיס", "ילקוט אין כיס"),
            ("אוזניות שאינן אלחוטיות", "אוזניות לא אלחוטיות"),
            ("תיק נטול רוכסן", "תיק ללא רוכסן"),
            ("שלט שאינו שחור", "שלט לא שחור"),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(clean(raw), expected)

    def test_approved_feature_counts_only(self):
        self.assertEqual(clean("תיק עם 2 כתפיות ו-3 כיסים"), "תיק עם שתי כתפיות שלושה כיסים")
        self.assertEqual(clean("תיק 4 ידיות 12 תאים 123456 4"), "תיק ארבע ידיות תאים")
        self.assertEqual(clean("שלט עם 3 לחצנים"), "שלט עם שלושה לחצנים")

    def test_device_capacity_is_not_a_phone_number(self):
        self.assertEqual(clean("טלפון 128GB"), "טלפון 128GB")
        self.assertEqual(clean("טלפון נייד 64 ג׳יגה"), "טלפון נייד 64GB")
        for raw in ("טלפון 0540000000", "טלפון נייד 050-0000000", "פלאפון 0520000000",
                    "הפלאפון 0520000000", "טלפוןנייד 0500000000"):
            self.assertIsNone(clean(raw))
        self.assertEqual(clean("תיק שחור. מספר טלפון 0540000000 כיס"), "תיק שחור")

    def test_numeric_fragments_are_not_features(self):
        self.assertEqual(clean("תיק 050-000-2 כיסים"), "תיק כיסים")
        self.assertEqual(clean("טאבלט 10.8in"), "טאבלט")

    def test_filtering_twice_preserves_supported_measurements(self):
        for raw in ("טאבלט 11 אינץ׳", "דיסק 64 ג׳יגה", "טלפון 128GB"):
            once = clean(raw)
            self.assertIsNotNone(once)
            self.assertEqual(clean(once), once)

    def test_new_words_are_also_redacted(self):
        self.assertEqual(clean("תיקגב קלמר כחול מתאם", private_clues="תיק גב",
                               location_label="כחול", owner_name="מתאם"), "קלמר")
        self.assertEqual(clean("שלט רמז: קלמר שחור"), "שלט")
        self.assertIsNone(clean("קלמר@example.org https://example.org/כונן"))
        self.assertIsNone(clean("אוזניות", private_clues="אזניות"))

    def test_development_items_survive_both_orders(self):
        path = Path(__file__).parent / "fixtures/text_matching/cases.json"
        cases = json.loads(path.read_text(encoding="utf-8"))
        for pair in cases:
            for kind in ("lost", "found"):
                with self.subTest(case=pair["case_id"], kind=kind):
                    text = clean(pair[kind])
                    self.assertIsNotNone(text)
                    self.assertEqual(clean(text), text)


if __name__ == "__main__":
    unittest.main()
