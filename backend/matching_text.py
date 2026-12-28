"""US08 / J03. Conservative Hebrew item vocabulary for external comparison.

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
""".split()
# Values, never unrecognized raw tokens, are copied into the output.
_WORDS = {word: word for word in _ITEMS + _FEATURES}
_WORDS.update({"ריצרץ": "רוכסן", "ריצרצ": "רוכסן", "פאוץ": "פאוץ׳",
               "בלוטות": "אלחוטי", "קייס": "כיסוי", "שמחזיר": "מחזיר"})
_NOUNS = {_WORDS[word] for word in _ITEMS}
_COUNTS = {"1": "אחד", "2": "שני", "3": "שלושה", "4": "ארבעה",
           "5": "חמישה", "6": "שישה"}
_COUNTED = set("גלגלים מפתחות כיסים תאים תווים כפתורים לחצנים רוכסנים".split())

# Only small counts next to item features and standard device sizes may survive.
_UNITS = {"gb": "GB", "גיגה": "GB", "אינץ": "in"}
_SIZES = {"GB": {"4", "8", "16", "32", "64", "128", "256", "512", "1024"},
          "in": {str(n) for n in range(6, 19)}}


def _measurement(token, following):
    match = re.fullmatch(r"([0-9]{1,4})(gb|גיגה|אינץ)?", token)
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
_TOKEN = re.compile(r"\w+")
_JOINERS = str.maketrans("", "", "'׳’\"״")


def _normalize(value):
    if not isinstance(value, str):
        return ""
    text = unicodedata.normalize("NFKC", value).casefold()
    return " ".join("".join(c for c in text if unicodedata.category(c)
                            not in ("Mn", "Cf")).split())


def _known(word):
    if word in _WORDS:
        return _WORDS[word]
    # Common Hebrew prefixes, e.g. וכיס, הרוכסן, ובצד.
    for prefix in ("וה", "וב", "ומ", "ו", "ה", "ב", "ל", "מ"):
        if word.startswith(prefix) and word[len(prefix):] in _WORDS:
            return _WORDS[word[len(prefix):]]
    return None


def _terms(text):
    tokens = _TOKEN.findall(text.translate(_JOINERS))
    for i, token in enumerate(tokens):
        following = tokens[i + 1] if i + 1 < len(tokens) else ""
        if token in _COUNTS and following in _COUNTED:
            word = _COUNTS[token]
        else:
            word = _known(token) or _measurement(token, following)
        if word:
            yield word


def object_description(row):
    """Return a compact description, or None if there is no safe object noun."""
    raw = row.get("description")
    if not isinstance(raw, str) or len(raw) > 2000:
        return None
    text = _normalize(raw)
    # Remove addresses and contact handles before recognizing any object words.
    text = " ".join(part for part in text.split() if not any(
        marker in part for marker in ("@", "://", "www.", ".co.il", ".com")))
    text = re.sub(r"(?<!\w)(?:טלפון|נייד|פלאפון|טל)\s*[:+\-]?\s*(?=[+(]?\d{2,})", " ", text)
    text = _BOUNDARY.split(text, maxsplit=1)[0]

    # Never load private evidence. If the caller already has structured values,
    # exclude their terms including recognized variants and punctuation.
    blocked = set()
    for field in ("location_label", "private_clues", "owner_name"):
        blocked.update(_terms(_normalize(row.get(field))))
    result = []
    for word in _terms(text):
        if word not in blocked and (not result or result[-1] != word):
            result.append(word)
    while result and result[-1] in ("עם", "של", "אין", "ללא", "בלי", "לא"):
        result.pop()
    if not _NOUNS.intersection(result):
        return None
    return " ".join(result)
