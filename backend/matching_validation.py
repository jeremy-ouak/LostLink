"""US08 / J06, J09A. Validate the whole answer against the two filtered texts."""

from dataclasses import dataclass
import logging
import re

from matching_text import ITEM_NOUNS, MISSING

_LOG = logging.getLogger(__name__)


@dataclass(frozen=True, repr=False)
class Match:
    """A caller label and two internal excerpts, never a grant of access."""

    label: str
    evidence: tuple[str, str]


# Normalize for comparison only, after checking the original words verbatim.
_PARTS = (
    "רוכסן רוכסנים", "כיס כיסים כיסי", "תא תאים תאי", "כפתור כפתורים לחצן לחצנים",
    "גלגל גלגלים גלגלי", "כתפייה כתפיה כתפיות", "מפתח מפתחות", "ידית ידיות",
    "מדבקה סטיקר", "אבזם אבזמים סוגר", "לוגו סמל", "תפר תפרים", "גומייה גומיה",
    "פס פסים", "רצועה רצועות רצועת", "כבל כבלים", "טבעת טבעות", "חריץ חריצים חריצי",
    "לולאה לולאות", "חישוק חישוקים", "מצלמות", "תווים", "כדור", "שיניים",
    "טלאי", "תליון", "להב", "מכסה", "מסגרת", "לשונית", "הדפס", "ראש", "ציור",
)
_GROUPS = (
    "שמאל משמאל שמאלית", "ימין מימין ימנית", "עגול עגולה עגולות עגולים מעוגל מעוגלת",
    "משולש משולשת", "מרובע מרובעת", "מרופד מרופדת מרופדות", "שבור שבורה שבורים",
    "שקוף שקופה", "אלחוטי אלחוטית אלחוטיות", "חוטי חוטית חוטיות", "סדק סדוק סדוקה",
    "אוזניות אוזניה אוזנייה אוזניית", "קדמי קדמית קדמיות", "אחורי אחורית אחוריות",
    "חיצוני חיצונית", "פנימי פנימית", "מסתובב מסתובבת",
    "קטן קטנה קטנים קטנות", "גדול גדולה גדולים גדולות", "רכב אוטו",
)
_COLORS = (
    "שחור שחורה שחורים שחורות", "לבן לבנה לבנים לבנות", "אפור אפורה",
    "אדום אדומה", "ירוק ירוקה ירקרק", "כתום כתומה תפוז", "צהוב צהובה לימון",
    "כחול כחולה", "סגול סגולה סגולות", "כסוף כסופה כסף", "ורוד ורודה",
    "חום חומה", "זהוב זהובה זהב", "בורדו יין", "טורקיז", "שמנת",
)
_COUNTS = ("אחד אחת יחיד יחידה", "שני שתי שניים שתיים זוג צמד", "שלוש שלושה",
           "ארבע ארבעה", "חמש חמישה", "שש שישה")
_CANON = {word: group.split()[0] for group in (*_PARTS, *_GROUPS, *_COLORS, *_COUNTS)
          for word in group.split()}
_COLOR = {group.split()[0] for group in _COLORS}
_NUMBER = {group.split()[0] for group in _COUNTS}
_PART = {group.split()[0] for group in _PARTS}
_NEGATIVE = {"בלי", "ללא", "אין", "לא"}
_ATTRIBUTE = {word: "color" for word in _COLOR}
_ATTRIBUTE.update({"ימין": "side", "שמאל": "side", "קדמי": "face", "אחורי": "face",
                   "חיצוני": "layer", "פנימי": "layer", "עגול": "shape",
                   "משולש": "shape", "מרובע": "shape", "חוטי": "connection",
                   "אלחוטי": "connection", "סדק": "crack", "שבור": "break",
                   "מחוק": "wear", "מרופד": "padding", "שקוף": "transparency"})
# Select only unambiguous heads. An accessory or compound may describe two items.
_KINDS = {word: group.split()[0] for group in (
    "תיק תיקים ילקוט תרמיל", "מזוודה מזוודת טרולי", "ארנק", "קלמר", "שקית",
    "שלט שלטים", "מפתח צרור צרורות", "עכבר", "אוזניות", "מקלדת", "מצלמה מצלמת",
    "מחשב לפטופ", "טלפון סמארטפון", "דיסק זיכרון כונן", "שעון", "טאבלט", "רמקול",
) for word in group.split()}
_GENERIC = (ITEM_NOUNS - _PART) | _NEGATIVE | _NUMBER | set((
    "של עם רק בלבד צבע בגוון צד גב יד צורת צורה רכב בית און קי נייד קטן גדול כהה בהיר בהירה "
    "עור בד פלסטיק מתכת גומי קנבס דיגיטלי דיגיטלית חכם חכמה אלחוטי חוטי"
).split())


def _words(text):
    words = []
    # A retained sentence break ends the current attribute scope. Keep it
    # separate from the preceding word for counts, units and negations.
    for word in text.replace(".", " . ").split():
        # At a sentence start, "missing" negates the following part or
        # count. Elsewhere retain the existing postpositive reading.
        if word in MISSING and (not words or words[-1] == "."):
            words.append("ללא")
        elif word == "ירקרק" and words and words[-1] == "כחול":
            words[-1] = "טורקיז"
        else:
            words.append(_CANON.get(word, word))
    return words


def _excerpt(value, text):
    if not isinstance(value, str) or not 0 < len(value) <= 160 or value != value.strip():
        return False
    # Both "part" and "part." are verbatim when a sentence ends in "part.".
    # Never remove an internal boundary or normalize the provider's excerpt.
    padded = f" {text} "
    return f" {value} " in padded or f" {value}. " in padded


def _facts(words):
    """Index explicit facts by their subject. Unmentioned facts have no entry."""
    facts = {}

    def add(subject, attribute, value, denied=False):
        facts.setdefault((subject, attribute, denied), set()).add(value)

    kinds = {_KINDS[w] for w in words if w in _KINDS}
    if len(kinds) == 1:
        add("item", "kind", next(iter(kinds)))
    subject = "item"
    for i, word in enumerate(words):
        previous = words[i - 1] if i else None
        before = words[i - 2] if i >= 2 else None
        after = words[i + 1] if i + 1 < len(words) else None
        negated = previous in _NEGATIVE
        measure = re.fullmatch(r"(\d+)(GB|in)", word)
        if measure:
            add("item", measure[2], measure[1], negated)
        elif word in _PART:
            subject = word
            count = previous if previous in _NUMBER else None
            if count is None and after == "אחד":
                count = after
            # "not two pockets" denies the count, not the existence of pockets.
            denies_count = previous in _NUMBER and before in _NEGATIVE
            # "without a red stripe" does not rule out a blue stripe.
            qualified_absence = negated and after in _ATTRIBUTE
            if not denies_count and not qualified_absence:
                add(word, "present", not negated and after not in MISSING)
            if count:
                add(word, "count", count, denies_count)
        elif word in _ATTRIBUTE:
            denied = negated or (before in _NEGATIVE and
                                 (previous in _PART or previous in {"צבע", "בגוון"}))
            add(subject, _ATTRIBUTE[word], word, denied)
        elif word in ITEM_NOUNS or word in {"עם", "."}:
            subject = "item"
    return facts


def _conflict(a, b):
    for (subject, attribute, denied), values in a.items():
        if values & b.get((subject, attribute, not denied), set()):
            return True
        other = b.get((subject, attribute, False))
        if not denied and other and values.isdisjoint(other):
            return True
    return False


def _distinctive(left, right, a, b):
    """A bare object, routine colour or generic part alone cannot justify a hit."""
    shared = (left & right) - _GENERIC - {"."}
    # A quote may omit "not". Only count an attribute affirmed on the
    # same subject in both texts. Different components may have the same colour.
    for word in shared & _ATTRIBUTE.keys():
        if not any(attr == _ATTRIBUTE[word] and not denied and word in values
                   and word in b.get((owner, attr, False), set())
                   for (owner, attr, denied), values in a.items()):
            shared.remove(word)
    if not shared:
        return False
    if shared - _PART - _COLOR or shared & {"טורקיז", "בורדו", "שמנת"}:
        return True
    # A short quote can be supported by a matching count or property in context.
    color_key = ("item", "color", False)
    item_colors = a.get(color_key, set()) & b.get(color_key, set())
    for (subject, attr, denied), values in a.items():
        if denied or subject not in _PART:
            continue
        other = b.get((subject, attr, False), set())
        if subject in shared and attr != "present" and values & other:
            return True
        if attr == "present" and True in values & other:
            # A common colour can support a described object with a shared
            # component and further detail. Do not transfer colour across parts.
            if shared & item_colors and any((subject, key, False) in facts for facts in (a, b)
                                            for key in ("count", "side", "shape")):
                return True
    return False


def _rejection(source, candidate, evidence):
    if (not isinstance(evidence, list) or len(evidence) != 2
            or not _excerpt(evidence[0], source) or not _excerpt(evidence[1], candidate)):
        return "unverifiable_excerpt"
    left, right = (set(_words(value)) for value in evidence)
    if left & _COLOR and right & _COLOR and not left & right & _COLOR:
        return "different_colors"
    if left & _PART and right & _PART and not left & right & _PART:
        # A mesh pocket and a mesh compartment can be the same feature.
        if "רשת" not in left & right or (left | right) & _PART != {"כיס", "תא"}:
            return "different_parts"
    a, b = _facts(_words(source)), _facts(_words(candidate))
    if _conflict(a, b):
        return "conflicting_facts"
    if not _distinctive(left, right, a, b):
        return "weak_evidence"
    return None


def _quote_options(text):
    """Index short, affirmative part phrases without rewriting source words."""
    options, context = {}, set()
    facts = _facts(_words(text))
    for sentence in text.split("."):
        tokens = sentence.split()
        if MISSING.intersection(tokens):
            continue
        words = [_CANON.get(token, token) for token in tokens]
        for i, word in enumerate(words):
            # Leave any remaining scope of a denial to the full comparison.
            if word in _NEGATIVE:
                break
            context.add(word)
            if word not in _PART or facts.get((word, "present", False)) != {True}:
                continue
            if i and words[i - 1] in _NUMBER:
                count = words[i - 1]
                if facts.get((word, "count", False)) == {count}:
                    options.setdefault(("count", word, count), " ".join(tokens[i - 1:i + 1]))
            j = i + 1
            if j < len(words) and words[j] in {"צבע", "בגוון"}:
                j += 1
            if j < len(words) and words[j] in _COLOR:
                color = words[j]
                if facts.get((word, "color", False)) == {color}:
                    options.setdefault(("color", word, color), " ".join(tokens[i:j + 1]))
    # A part, ordinary qualifier or object name cannot corroborate itself.
    detail = context - _GENERIC - _PART - _ATTRIBUTE.keys() - _KINDS.keys()
    return options, detail


def paired_excerpts(query, candidate):
    """Offer a quote pair before generation, never a match or a repaired answer."""
    left, a = _quote_options(query)
    right, b = _quote_options(candidate)
    if not a.intersection(b):
        return None
    shared = left.keys() & right.keys()
    for kind in ("count", "color"):
        keys = [k for k in shared if k[0] == kind]
        if not keys:
            continue
        if len(keys) != 1:
            return None
        key = keys[0]
        quotes = [left[key], right[key]]
        if _rejection(query, candidate, quotes) is None:
            return tuple(quotes)
        return None
    return None


def validate_matches(rows, query, candidates, labels) -> list[Match]:
    """Return all suggestions in rank order, or fail the entire answer."""
    if not isinstance(rows, list):
        raise ValueError("invalid_gemini_response")
    seen = set()
    matches = []
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"label", "evidence"}:
            raise ValueError("invalid_match")
        alias = row["label"]
        if (not isinstance(alias, str) or alias not in candidates or alias not in labels
                or alias in seen):
            raise ValueError("invalid_candidate")
        reason = _rejection(query, candidates[alias], row["evidence"])
        if reason:
            # Fixed codes only. Never log a label, source text or model output.
            _LOG.info("matching_rejection=%s", reason)
            raise ValueError("invalid_evidence")
        seen.add(alias)
        matches.append(Match(labels[alias], tuple(row["evidence"])))
    return matches
