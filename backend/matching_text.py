"""US08 / J03, J09A. Conservative Hebrew item vocabulary for external comparison.

Emit only words selected from local lists. Unknown free text is never the
fallback. This can lose detail and is not a general-purpose name detector.
"""

import re
import unicodedata


# Object nouns are separate so an address, a colour or a name alone is not
# treated as an item. Extend these lists only with reviewed, generic words.
_ITEMS = """
תיק תיקים ילקוט תרמיל שקית מזוודה מזוודת טרולי פאוץ ארנק נרתיק כיסוי תיקייה
אוזניות אוזניה אוזנייה מטען סוללה רמקול עכבר מחשב לפטופ טאבלט טלפון נייד סמארטפון
דיסק זיכרון מצלמה שעון מקלדת כבל מסך שלט מיקרופון קורא מכשיר
מפתח מפתחות צרור מחזיק מנעול
קלמר תיקיית שק צידנית
אוזניית מתאם כונן פנס מחשבון רחפן מקרן מודם נתב
מצלמת סוללת נגן קונסולה מגבר משדר מטענים
מנעולים שלטים מחזיקי צרורות צילינדר
""".split()
_FEATURES = """
גב צד יד מותן ריצה טיולים ספורט קניות בד עור קנבס רשת פלסטיק מתכת כסף זהב
גומי פליז נחושת קשיח קשיחה רך רכה שקוף שקופה קטן קטנה קטנים גדול גדולה גדולים
ארוך ארוכה קצר קצרה רחב רחבה דק דקה בולט עגול עגולה עגולים מרובע מרובעת משולש
אלכסוני אלכסונית ישר שטוח שטוחה מלבני מלבנית משונן חלק חלקה מחורץ מחורצת
שחור שחורה שחורים שחורות לבן לבנה לבנים לבנות אפור אפורה כחול כחולה כהה בהיר
בהירה צהוב צהובה אדום אדומה ירוק ירוקה ירקרק כתום כתומה ורוד ורודה סגול סגולה
סגולות חום חומה צבע בגוון טורקיז שמנת בורדו זהוב זהובה כסוף כסופה לימון לימונים
יין תפוז רוכסן רוכסנים כיס כיסים תא תאים אבזם סוגר ידית ידיות רצועה רצועות
כתפייה כתפיה כתפיות מרופדות מרופד גלגל גלגלים גלגלת תפר חוט טלאי הדפס תווים חללית
מדבקה סטיקר כדור פורח לוגו סמל פס מחזיר אור פינה שבור שבורה סדק סדוק סדוקה
מסביב ימין שמאל מימין משמאל למעלה למטה קדמי קדמית אחורי אחורית צדדים פינות
אלחוטי אלחוטיות קשת כפתור כפתורים לחצן לחצנים אמצעי מחוק כרית ריפוד קבוע
קייס טבעת טבעות לב מצלמות מגן מכסה מסתובב מסתובבת ארגונומי אגודל חיבור ציר און קי
רכב אוטו אופניים בית דלת להב ראש קפיצי מתקפל לולאה פותחן בקבוקים גיטרה צב
רגל פעמון תליון גומייה גומיה חריץ שיניים חישוק צורת צינור חלול כף
אחד אחת שני שתי שניים שתיים זוג צמד שלושה שלוש ארבע ארבעה חמישה חמש שישה שש
יחיד יחידה בלבד בלי ללא אין רק לא עם של
חריצים כיסי צורה ציור דוגמה שמאלית ימנית בלון תפרים חלקים בולטות חסרה משולשת
מתכתית גדולות קטנות נפרדים לוח מרופדת זרוע מסגרת תיקון עגולות
גלגלי לשונית אבזמים תאי לולאות ריפודים חישוקים כבלים חריצי פסים
חיצוני חיצונית פנימי פנימית עליון עליונה תחתון תחתונה קדמיות אחוריות רגליים
חזית תחתית מאחור לפנים קצה אורך פתוח פתוחה סגור סגורה נסגר נסגרת סגירה
חרוט מוטבע זכוכית לחיצה נפתח מובנה מובנית דמוי מודפסים תפורה תפורות
כרוכה מלופפת הוחלפה אוזן אוזניים מוזיקה עטיפה נשלף נשלפת נפרד נפרדת
קשיחים רכים מחודד משוננת מעוגל מעוגלת שבורים חסר חסרים צמודה כפול כפולה
טעינה ניידת חכם חכמה אלחוטית חוטי חוטית חוטיות מגע תצוגה אחסון נפח
רצועת פקק כרטיס כרטיסים דיגיטלי דיגיטלית סיליקון ניילון קטיפה
""".split()
# Values, never unrecognized raw tokens, are copied into the output.
_WORDS = {word: word for word in _ITEMS + _FEATURES}
_WORDS.update({"ריצרץ": "רוכסן", "ריצרצ": "רוכסן", "פאוץ": "פאוץ׳",
               "בלוטות": "אלחוטי", "קייס": "כיסוי", "שמחזיר": "מחזיר"})
_WORDS.update({
    "תיקיה": "תיקייה", "מזודה": "מזוודה", "מזודת": "מזוודת",
    "פאוצ": "פאוץ׳", "אזניות": "אוזניות", "אזניה": "אוזנייה",
    "אזנייה": "אוזנייה", "זכרון": "זיכרון", "פלאפון": "טלפון",
    "סמרטפון": "סמארטפון",
    "גומיה": "גומייה", "בודד": "יחיד", "בודדת": "יחידה",
    "נחושתי": "נחושת", "נחושתית": "נחושת", "מעוגלות": "עגולות",
    "משמאל": "שמאל", "מימין": "ימין",
    "שמסתובב": "מסתובב", "שמסתובבת": "מסתובבת", "שנפתח": "נפתח",
    "אינו": "לא", "אינה": "לא",
    "אינם": "לא", "אינן": "לא", "נטול": "ללא", "נטולת": "ללא",
    "שאין": "אין", "שלא": "לא", "שללא": "ללא", "שבלי": "בלי",
    "בלא": "ללא", "מבלי": "בלי", "שאינו": "לא", "שאינה": "לא",
    "שאינם": "לא", "שאינן": "לא", "איננו": "לא",
    # Only these reviewed compounds can be split into multiple words.
    "תיקגב": "תיק גב", "תיקיד": "תיק יד", "תיקצד": "תיק צד",
    "דיסקאוןקי": "דיסק און קי", "אונקי": "און קי", "אוןקי": "און קי",
    "מחשבנייד": "מחשב נייד", "מחזיקמפתחות": "מחזיק מפתחות",
    "טלפוןנייד": "טלפון נייד",
})
ITEM_NOUNS = frozenset(_WORDS[word] for word in _ITEMS)
_COUNTS = {"1": "אחד", "2": "שני", "3": "שלושה", "4": "ארבעה",
           "5": "חמישה", "6": "שישה"}
_COUNTED = set(("גלגלים מפתחות כיסים תאים תווים כפתורים לחצנים רוכסנים "
                "כיסי תאי חריצים כבלים פסים אבזמים").split())
_FEMININE = set("רצועות ידיות כתפיות מצלמות טבעות לולאות".split())
_FEMININE_COUNTS = dict(zip(_COUNTS, "אחת שתי שלוש ארבע חמש שש".split()))

# Only small counts next to item features and standard device sizes may survive.
_UNITS = {"gb": "GB", "גיגה": "GB", "אינץ": "in", "in": "in"}
_SIZES = {"GB": {"4", "8", "16", "32", "64", "128", "256", "512", "1024"},
          "in": {str(n) for n in range(6, 19)}}


def _measurement(token, following):
    match = re.fullmatch(r"([0-9]{1,4})(gb|גיגה|אינץ|in)?", token)
    if match:
        unit = _UNITS.get(match[2] or following)
        if unit and match[1] in _SIZES[unit]:
            return match[1] + unit
    return None


# Stop at explicit contact, owner, address, serial number or private-note labels.
_BOUNDARY = re.compile(
    r"(?<!\w)(?:ו?[בהל]?(?:רחוב|רח׳|רח'|שדרות|סמטת|שכונת|כתובת|מיקום|כניסה|קומה|דירה|ליד|אצל|"
    r"איש קשר|פרטי קשר|נא לפנות|שמי|שמו|שמה|שם|שייך|להתקשר|התקשרו|ליצירת קשר|טלפון ליצירת קשר|"
    r"מספר טלפון|מספר סידורי|רמזים|רמז|פרט|סימן|סימנים|סימני|"
    r"קוד|סיסמה|וואטסאפ|מייל|סוד|חסוי|חסויה|פרטי|פרטית)"
    r"|name|contact|location|address|private|clue|serial|email|whatsapp)(?!\w)"
)
# Keep serial, phone and decimal fragments together. Never interpret the last
# digit of a code as a feature count, or the fraction alone as a screen size.
_TOKEN = re.compile(r"\d+(?:[-./]\d+)+\w*|\w+")
_JOINERS = str.maketrans("", "", "'׳’\"״")
_PHONE = re.compile(
    r"(?<!\w)ו?[בהלמ]?(?:טלפון(?:\s*נייד)?|נייד|פלאפון|טל)\s*[:+\-]?\s*"
    r"(?=[+(]?\d{2,})"
)


def _normalize(value):
    if not isinstance(value, str):
        return ""
    text = unicodedata.normalize("NFKC", value).casefold()
    return " ".join("".join(c for c in text if unicodedata.category(c)
                            not in ("Mn", "Cf")).split())


def _known(word):
    if word in _WORDS:
        return _WORDS[word]
    # ותיק commonly means "veteran". It cannot establish a bag on its own.
    if word in {"ותיק", "ותיקים"}:
        return None
    # Prefer the longest stem. At most one conjunction and one attached
    # prefix, never an unrestricted chain of dropped letters.
    stem = word.removeprefix("ו")
    if stem in _WORDS:
        return _WORDS[stem]
    if stem.startswith(("ה", "ב", "ל", "מ")):
        return _WORDS.get(stem[1:])
    return None


def _terms(text):
    tokens = _TOKEN.findall(text.translate(_JOINERS))
    for i, token in enumerate(tokens):
        following = tokens[i + 1] if i + 1 < len(tokens) else ""
        if token in _COUNTS and following in _FEMININE:
            word = _FEMININE_COUNTS[token]
        elif token in _COUNTS and following in _COUNTED:
            word = _COUNTS[token]
        else:
            word = _known(token) or _measurement(token, following)
        if word:
            yield from word.split()


def _phone_label(match):
    # A contact number does not make a report about a phone. An explicitly
    # measured device capacity does. Check the unit before removing the noun.
    tail = match.string[match.end():].translate(_JOINERS)
    tokens = _TOKEN.findall(tail)
    if tokens and _measurement(tokens[0], tokens[1] if len(tokens) > 1 else ""):
        return match[0]
    return " "


# A condition or negation can otherwise appear to modify the next
# sentence after token filtering. Emit a fixed separator, never raw punctuation.
_SENTENCE_END = re.compile(r"[.!?]+(?=\s|$)")
_NEGATION = frozenset({"לא", "אין", "ללא", "בלי"})
_DANGLING = _NEGATION | {"עם", "של"}
MISSING = frozenset({"חסר", "חסרה", "חסרים"})
_NEGATIVE_START = _NEGATION | MISSING
_SCOPED = _NEGATIVE_START | frozenset(
    "מחוק סדק סדוק סדוקה שבור שבורה שבורים".split()
)


def _phrases(text, blocked):
    """Redact each sentence before joining any surviving descriptions."""
    phrases = []
    for sentence in _SENTENCE_END.split(text):
        words = []
        for word in _terms(sentence):
            if word not in blocked and (not words or words[-1] != word):
                words.append(word)
        while words and words[-1] in _DANGLING:
            words.pop()
        if not words:
            continue
        if not phrases or words[0] in _NEGATIVE_START or not _SCOPED.isdisjoint(phrases[-1]):
            phrases.append(words)
        else:
            # Keep the existing compact representation for ordinary fragments.
            if phrases[-1][-1] == words[0]:
                words = words[1:]
            phrases[-1].extend(words)
    return phrases


def object_description(row):
    """Return a compact description, or None if there is no safe object noun."""
    raw = row.get("description")
    if not isinstance(raw, str) or len(raw) > 2000:
        return None
    text = _normalize(raw)
    # Remove addresses and contact handles before recognizing any object words.
    text = " ".join(part for part in text.split() if not any(
        marker in part for marker in ("@", "://", "www.", ".co.il", ".com")))
    text = _BOUNDARY.split(text, maxsplit=1)[0]
    text = _PHONE.sub(_phone_label, text)

    # Never load private evidence. If the caller already has structured values,
    # exclude their terms including recognized variants and punctuation.
    blocked = set()
    for field in ("location_label", "private_clues", "owner_name"):
        blocked.update(_terms(_normalize(row.get(field))))
    phrases = _phrases(text, blocked)
    if not any(ITEM_NOUNS.intersection(words) for words in phrases):
        return None
    return ". ".join(" ".join(words) for words in phrases)
