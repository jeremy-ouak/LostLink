"""AB#110 · Score two saved rankings locally. Never export the report texts."""

from collections import Counter
import csv
from io import StringIO
import re

_VERSIONS = ("J09", "J09A")
_STATUSES = ("ok", "invalid", "blocked", "error")
_OUTCOMES = {
    "top3": "בשלישייה הראשונה", "below_top3": "מחוץ לשלישייה",
    "missed": "ההתאמה לא הוצעה", "false_alarm": "התראת שווא",
    "correct_empty": "אין הצעות, כצפוי", "invalid": "תשובה שנדחתה",
    "blocked": "נחסם", "error": "תקלה", "not_run": "לא הורץ",
}
_CHANGES = {"win": "שיפור", "regression": "נסיגה", "both_correct": "הצלחה בשתיהן",
            "both_wrong": "כישלון בשתיהן", "unpaired": "אין הכרעה משותפת"}
_CORRECT = {"top3", "correct_empty"}


def _code(value):
    """Only short machine identifiers are allowed in a report or spreadsheet."""
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:+-]{0,127}", value):
        raise ValueError("invalid_report_code")
    return value


def _score(target, result):
    status = result["status"]
    ranking = result["ranking"]
    ms = result.get("ms")
    if (status not in (*_STATUSES, "not_run") or not isinstance(ranking, list)
            or not re.fullmatch(r"[a-z0-9_]{0,96}", result.get("reason", ""))
            or any(type(i) is not int or not 1 <= i <= 5 for i in ranking)
            or len(set(ranking)) != len(ranking) or (status != "ok" and ranking)
            or (ms is not None and (type(ms) is not int or ms < 0))):
        raise ValueError("invalid_result")

    rank = top3 = alarm = ""
    outcome = status
    if status == "ok" and target:
        rank = ranking.index(target) + 1 if target in ranking else ""
        top3 = str(target in ranking[:3]).lower()
        outcome = "missed" if not rank else "top3" if rank <= 3 else "below_top3"
    elif status == "ok":
        alarm = str(bool(ranking)).lower()
        outcome = "false_alarm" if ranking else "correct_empty"

    return dict(status=status, ranking=" ".join(map(str, ranking)), rank=rank, top3=top3,
                false_alarm=alarm, outcome=outcome, reason=result.get("reason", ""),
                ms=ms, at=_code(result["at"]) if result.get("at") else "")


def _change(old, new):
    if old["status"] != "ok" or new["status"] != "ok":
        return "unpaired"
    a, b = old["outcome"] in _CORRECT, new["outcome"] in _CORRECT
    if a == b:
        return "both_correct" if a else "both_wrong"
    return "win" if b else "regression"


def _summary(version, results):
    counts = Counter(r["outcome"] for r in results)
    pos = counts["top3"] + counts["below_top3"] + counts["missed"]
    neg = counts["false_alarm"] + counts["correct_empty"]
    hits = f'{counts["top3"]}/{pos}' if pos else "—"
    alarms = f'{counts["false_alarm"]}/{neg}' if neg else "—"
    return f"| {version} | {pos + neg} | {hits} | {alarms} |"


def _cell(row):
    order = f'`{row["ranking"]}`' if row["ranking"] else "ריקה" if row["status"] == "ok" else "—"
    detail = f' (`{row["reason"]}`)' if row["reason"] else ""
    return f'{order} · {_OUTCOMES[row["outcome"]]}{detail}'


def render(cases, expected, runs, meta) -> tuple[str, str]:
    """Return paired CSV without BOM, then a Hebrew Markdown report."""
    ids = [_code(c["id"]) for c in cases]
    if (not ids or len(set(ids)) != len(ids) or set(ids) != set(expected)
            or any(type(t) is not int or not 0 <= t <= 5 for t in expected.values())
            or set(runs) != set(_VERSIONS) or any(set(r) - set(ids) for r in runs.values())):
        raise ValueError("invalid_case_set")

    partial = meta["partial"] or any(set(run) != set(ids) for run in runs.values())
    provenance = dict(model=_code(meta["model"]), dataset=_code(meta["dataset"]),
                      sealed_at=_code(meta["at"]), partial=partial,
                      note=_code(meta["note"]) if meta.get("note") else "")
    for v in _VERSIONS:
        provenance[v + "_commit"] = _code(meta["commits"][v])
        provenance[v + "_engine"] = _code(meta["engines"][v])

    all_rows = {v: [] for v in _VERSIONS}
    paired = {v: [] for v in _VERSIONS}
    changes = Counter()
    table, rows = [], []
    for case in cases:
        key = case["id"]
        if len(case["candidates"]) != 5:
            raise ValueError("invalid_candidate_count")
        category = case["category"]
        if not re.fullmatch(r"[\w][\w -]{0,63}", category):
            raise ValueError("invalid_category")
        target = expected[key]
        row = dict(case_id=key, category=category, expected_position=target)
        scored = {}
        for v in _VERSIONS:
            result = runs[v].get(key, {"status": "not_run", "ranking": []})
            scored[v] = _score(target, result)
            all_rows[v].append(scored[v])
            row.update({f"{v}_{k}": value for k, value in scored[v].items()})
        change = _change(scored["J09"], scored["J09A"])
        changes[change] += 1
        if change != "unpaired":
            for v in _VERSIONS:
                paired[v].append(scored[v])
        rows.append(dict(row, comparison=change, **provenance))
        table.append(f"| `{key}` | {target or 'אין'} | {_cell(scored['J09'])} | "
                     f"{_cell(scored['J09A'])} | {_CHANGES[change]} |")

    csv_text = StringIO(newline="")
    writer = csv.DictWriter(csv_text, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)

    n = len(ids)
    positives = sum(bool(t) for t in expected.values())
    lines = [
        "# השוואת מנועי התאמת טקסט · J09B · משימה 110", "",
        f"מדגם של {n} חיפושים עם חמישה מועמדים לכל חיפוש. ב־{positives} יש התאמה וב־{n - positives} אין.", "",
    ]
    if partial:
        note = " ההרצה נעצרה בגלל מגבלת המכסה." if provenance["note"] == "quota" else ""
        lines.extend(["**דוח חלקי.**" + note, ""])
    lines.extend([
        "## תוצאות בכל גרסה", "",
        "| גרסה | הכרעות | התאמות בשלישייה מתוך החיוביים | התראות שווא מתוך השליליים |",
        "|---|---:|---:|---:|", *(_summary(v, all_rows[v]) for v in _VERSIONS), "",
        "המכנים כוללים רק חיפושים עם תשובה תקינה. רשימה ריקה היא הכרעה. "
        "בחיפוש ללא התאמה, הצעה אחת או יותר נספרת כהתראת שווא אחת. קו מפריד מציין שאין מכנה מתאים.", "",
        "| גרסה | רשימות ריקות תקינות | נדחו | נחסמו | תקלות | לא הורצו | סך הכול ללא הכרעה |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    for v, items in all_rows.items():
        status = Counter(r["status"] for r in items)
        empty = sum(r["status"] == "ok" and not r["ranking"] for r in items)
        lines.append(f"| {v} | {empty} | {status['invalid']} | {status['blocked']} | "
                     f"{status['error']} | {status['not_run']} | {n - status['ok']} |")
    lines.extend([
        "", "## חיפושים שבהם שתי הגרסאות הכריעו", "",
        "| גרסה | הכרעות משותפות | התאמות בשלישייה מתוך החיוביים | התראות שווא מתוך השליליים |",
        "|---|---:|---:|---:|", *(_summary(v, paired[v]) for v in _VERSIONS), "",
        f"שיפורים ב־J09A לעומת J09 — {changes['win']}. נסיגות — {changes['regression']}. "
        f"הצלחות בשתיהן — {changes['both_correct']}. כישלונות בשתיהן — {changes['both_wrong']}. "
        f"ללא הכרעה משותפת — {changes['unpaired']}.", "",
        "שיפור הוא מעבר מכישלון להצלחה ונסיגה היא המעבר ההפוך. "
        "הצלחה היא התאמה נכונה בשלוש הראשונות או היעדר הצעות כשאין התאמה.", "",
        "## פירוט החיפושים", "",
        "המספרים הם מיקומי המועמדים בקלט, לפי סדר ההצעות מהראשונה לאחרונה. קו מפריד מציין שאין הכרעה.", "",
        "| מקרה | צפוי | J09 | J09A | שינוי |", "|---|---:|---|---|---|", *table, "",
        "## פרטי ההרצה", "",
        f"- נעילת התוצאות — `{meta['at']}`", f"- מודל בשתי הגרסאות — `{meta['model']}`",
        f"- מזהה המדגם — `{meta['dataset']}`",
        *(f"- {v} · גרסת קוד `{meta['commits'][v]}` · מנוע `{meta['engines'][v]}`" for v in _VERSIONS),
        "", "## מגבלות והחלטת הצוות לפני המיזוג", "",
        "נבדק טקסט בלבד. התוצאות אינן קובעות אם הושגו יעדי F03. "
        "בכל חיפוש היו חמישה מועמדים. לכן הבדיקה אינה בוחנת את הגבלת הציטוטים הייחודית להשוואה מול מועמד יחיד. "
        "המדגם מוגבל ותשובות המודל עשויות להשתנות בין הרצות. מגבלת מכסה או תקלה עלולה "
        "לצמצם את מספר ההכרעות המשותפות ולהטות את ההשוואה.", "",
        "- גרסה להצגה — טרם נקבעה", "- נימוק וסיכונים שנותרו — להשלמת הצוות",
        "- תאריך ואישור הצוות — להשלמה", "",
    ])
    return csv_text.getvalue(), "\n".join(lines)
