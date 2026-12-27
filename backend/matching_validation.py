"""US08 / J06. Validate a complete answer against this request's filtered texts."""

from dataclasses import dataclass
import re


@dataclass(frozen=True, repr=False)
class Match:
    """A caller label and two internal excerpts, never a grant of access."""

    label: str
    evidence: tuple[str, str]


# Only normalize for comparison, after checking the original words verbatim.
_GROUPS = (
    "רוכסן רוכסנים", "כיס כיסים כיסי", "תא תאים", "כפתור כפתורים לחצן לחצנים",
    "גלגל גלגלים", "כתפייה כתפיה כתפיות", "מפתח מפתחות", "ידית ידיות",
    "מדבקה סטיקר", "אבזם סוגר", "לוגו סמל", "תפר תפרים", "גומייה גומיה",
    "משמאל שמאל שמאלית", "מימין ימין ימנית", "עגול עגולה עגולות עגולים",
    "משולש משולשת", "מרופד מרופדת מרופדות", "שבור שבורה", "שקוף שקופה",
    "אלחוטי אלחוטיות", "סדק סדוק סדוקה", "אוזניות אוזניה אוזנייה",
)
_COLORS = (
    "שחור שחורה שחורים שחורות", "לבן לבנה לבנים לבנות", "אפור אפורה",
    "אדום אדומה", "ירוק ירוקה ירקרק", "כתום כתומה תפוז", "צהוב צהובה לימון",
    "כחול כחולה", "סגול סגולה סגולות", "כסוף כסופה כסף", "ורוד ורודה",
    "חום חומה", "זהוב זהובה זהב", "בורדו יין", "טורקיז", "שמנת",
)
_COUNTS = ("אחד אחת יחיד יחידה", "שני שתי שניים שתיים זוג צמד", "שלוש שלושה",
           "ארבע ארבעה", "חמש חמישה", "שש שישה")
_CANON = {word: group.split()[0] for group in (*_GROUPS, *_COLORS, *_COUNTS)
          for word in group.split()}
_COLOR = {group.split()[0] for group in _COLORS}
_NUMBER = {group.split()[0] for group in _COUNTS}
_PART = set("רוכסן כיס תא כפתור גלגל כתפייה מפתח ידית תווים כבל טבעת רצועה מצלמות כדור שיניים".split())
_NEGATIVE = {"בלי", "ללא", "אין", "לא"}
_GENERIC = set(("של עם רק בלבד צבע בגוון צד גב יד צורת צורה תיק תיקים תרמיל ילקוט מפתח "
                "צרור מכשיר מפתחות טלפון נייד מחשב עכבר אוזניות מסך דיסק שעון שלט "
                "מזוודה טרולי ארנק שקית פאוץ׳ טאבלט").split())


def _words(text):
    text = text.replace("כחול ירקרק", "טורקיז")
    return [_CANON.get(word, word) for word in text.split()]


def _excerpt(value, text):
    return (isinstance(value, str) and 0 < len(value) <= 160 and value == value.strip()
            and f" {value} " in f" {text} ")


def _facts(text):
    """Use local context so a quote cannot hide a negation, count or capacity."""
    facts = {}
    words = _words(text)
    for i, word in enumerate(words):
        measure = re.fullmatch(r"(\d+)(GB|in)", word)
        if measure:
            facts.setdefault(measure[2], set()).add(measure[1])
        previous = words[i - 1] if i else None
        if word in _COLOR:
            facts.setdefault(("affirmed", word), set()).add(previous not in _NEGATIVE)
        if word not in _PART:
            continue
        after = words[i + 1] if i + 1 < len(words) else None
        count = previous if previous in _NUMBER else None
        if count is None and after == "אחד":
            count = after
        if count:
            facts.setdefault(("count", word), set()).add(count)
        negated = previous in _NEGATIVE or (previous in _NUMBER and i >= 2
                                            and words[i - 2] in _NEGATIVE)
        facts.setdefault(("present", word), set()).add(not negated)
    return facts


def _supported(source, candidate, evidence):
    if (not isinstance(evidence, list) or len(evidence) != 2
            or not _excerpt(evidence[0], source) or not _excerpt(evidence[1], candidate)):
        return False

    left, right = (set(_words(value)) for value in evidence)
    if not ((left & right) - _GENERIC - _NUMBER - _NEGATIVE):
        return False
    # Do not use a shared colour to justify claims about two different parts.
    if left & _COLOR and right & _COLOR and not left & right & _COLOR:
        return False
    if left & _PART and right & _PART and not left & right & _PART:
        # A mesh pocket and a mesh compartment can be the same feature.
        if "רשת" not in left & right or (left | right) & _PART != {"כיס", "תא"}:
            return False
    # Check both complete texts, not just the fragments chosen by the model.
    a, b = _facts(source), _facts(candidate)
    return all(a[key] == b[key] for key in a.keys() & b.keys())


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
        if not _supported(query, candidates[alias], row["evidence"]):
            raise ValueError("invalid_evidence")
        seen.add(alias)
        matches.append(Match(labels[alias], tuple(row["evidence"])))
    return matches
