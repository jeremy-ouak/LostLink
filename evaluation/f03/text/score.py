"""J09. Score a saved ranking locally, after all decisions in the batch."""

from collections import Counter
import csv
from io import StringIO
import re


_LABELS = {
    "top3": "בשלוש הראשונות", "below_top3": "מתחת למקום השלישי",
    "missed": "המציאה הנכונה לא הוצעה", "false_alarm": "התראת שווא",
    "correct_empty": "אין הצעה, כצפוי", "invalid": "תשובה פסולה",
    "blocked": "נחסם", "error": "תקלה", "interrupted": "ההרצה הופסקה",
    "running": "בהרצה", "not_run": "לא הורץ",
}
_PENDING = ("invalid", "blocked", "error", "interrupted", "running", "not_run")


def _expected(text, cases):
    reader = csv.reader(StringIO(text.removeprefix("\ufeff")), strict=True)
    labels = {}
    try:
        if next(reader, []) != ["case_id", "expected_match", "reason_he"]:
            raise ValueError("invalid_header")
        for case_id, value, _reason in reader:
            if case_id in labels or value not in ("true", "false"):
                raise ValueError("invalid_label")
            labels[case_id] = value == "true"
    except (ValueError, csv.Error):
        raise ValueError("invalid_expected_csv") from None
    if labels.keys() != cases.keys() or len(labels) != 40 or sum(labels.values()) != 20:
        raise ValueError("invalid_expected_set")
    return labels


def _row(key, positive, pool, result):
    """A failed or absent decision is neither a miss nor an empty success."""
    status = result.get("status")
    order = result.get("order")
    detail, utc, ms = result.get("detail", ""), result.get("utc", ""), result.get("ms")
    if (status not in ("ok", *_PENDING) or not isinstance(order, list)
            or len(pool) != 5 or key not in pool or len(set(pool)) != 5
            or any(not isinstance(x, str) or x not in pool for x in order)
            or len(set(order)) != len(order) or (status != "ok" and order)
            or not isinstance(detail, str) or not re.fullmatch(r"[a-z0-9_]*", detail)
            or not isinstance(utc, str) or (utc and not re.fullmatch(r"\d[0-9T:Z.+-]+", utc))
            or (ms is not None and (type(ms) is not int or ms < 0))):
        raise ValueError("invalid_result")

    rank = top3 = alarm = ""
    outcome = status
    if status == "ok" and positive:
        outcome = "missed"
        if key in order:
            rank = order.index(key) + 1
            outcome = "top3" if rank <= 3 else "below_top3"
        top3 = str(outcome == "top3").lower()
    elif status == "ok":
        alarm = str(bool(order)).lower()
        outcome = "false_alarm" if order else "correct_empty"
    return dict(case_id=key, expected_match=str(positive).lower(), status=status,
                order=" ".join(order), rank=rank, top3=top3, false_alarm=alarm,
                outcome=outcome, detail=detail, ms=ms, utc=utc)


def render(cases, pools, expected_csv, results, meta) -> tuple[str, str, str]:
    """Return Hebrew Markdown, CSV (no BOM) and a compact ASCII console summary."""
    labels = _expected(expected_csv, cases)
    if (cases.keys() != pools.keys() or not results.keys() <= cases.keys()
            or any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", k) for k in cases)):
        raise ValueError("invalid_case_ids")

    rows, counts, table, example = [], Counter(), [], []
    for key, case in cases.items():
        result = results.get(key, {"status": "not_run", "order": []})
        row = _row(key, labels[key], pools[key], result)
        rows.append(dict(row, model=meta["model"], commit=meta["commit"]))
        outcome = row["outcome"]
        counts[outcome] += 1
        expected = f"`{key}`" if labels[key] else "אין"
        actual = "אין" if row["status"] == "ok" else "—"
        if row["order"]:
            actual = f"`{row['order']}`"
        description = _LABELS[outcome]
        if row["detail"]:
            description += f" (`{row['detail']}`)"
        table.append(f"| `{key}` | {expected} | {actual} | {row['rank'] or '—'} | {description} |")

        # Pick by input order, regardless of whether the engine succeeded.
        if (not example and labels[key] and row["status"] == "ok"
                and case["lost"].strip() != case["found"].strip()):
            example = [
                f"## אותו חפץ בשני ניסוחים · `{key}`", "",
                "זהו המקרה החיובי הראשון לפי סדר הקלט עם שני ניסוחים שונים ותשובה תקינה. "
                "אלה התיאורים הבדויים המקוריים. למודל נשלחו רק התיאורים המסוננים וסימונים זמניים.", "",
                f"- אובדן — {case['lost']}", f"- מציאה — {case['found']}",
                f"- תוצאה — {description}" + (f", מקום {row['rank']}" if row['rank'] else ""), "",
            ]

    csv_text = StringIO(newline="")
    writer = csv.DictWriter(csv_text, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)

    hits, alarms = counts["top3"], counts["false_alarm"]
    pos = hits + counts["below_top3"] + counts["missed"]
    neg = alarms + counts["correct_empty"]
    valid = pos + neg
    pending = " · ".join(f"{_LABELS[s]} {counts[s]}" for s in _PENDING if counts[s])
    lines = [
        "# בדיקת התאמת טקסט בעברית · J09 · משימה 108", "",
        f"**{valid} מתוך 40 מקרים קיבלו תשובה תקינה.** " + (pending or "כל המקרים נבדקו."), "",
        "| מדד | מספר מקרים | תשובות תקינות מתוך 20 | ללא הכרעה |",
        "|---|---:|---:|---:|",
        f"| המציאה הנכונה בשלוש הראשונות | {hits} | {pos} | {20 - pos} |",
        f"| התראות שווא | {alarms} | {neg} | {20 - neg} |", "",
        f"- דירוג רביעי או חמישי במקרים חיוביים — {counts['below_top3']}",
        f"- מקרים חיוביים שבהם המציאה הנכונה לא הוצעה — {counts['missed']}",
        "- כל מקרה שלילי שבו הוצע חפץ אחד לפחות נספר כהתראת שווא אחת.", "",
        "המדדים כוללים רק תשובות תקינות. בדיקה זו עוסקת בטקסט בלבד. "
        "את יעדי F03 בוחנים בהערכה המלאה עם תמונות.", "",
        *(example or ["עדיין אין מקרה חיובי עם שני ניסוחים שונים ותשובה תקינה להדגמה.", ""]),
        "## תוצאות לפי מקרה", "",
        "סדר ההצעות הוא סדר הדירוג, החל במקום הראשון. ״אין״ מציין רשימה ריקה תקינה. "
        "קו מפריד מציין נתון חסר או לא רלוונטי.", "",
        "| אובדן | מציאה צפויה | הצעות לפי דירוג | מקום המציאה הצפויה | תוצאה |",
        "|---|---|---|---:|---|", *table, "",
        "## גרסת הבדיקה", "",
        f"- תחילת ההרצה לפי UTC — `{meta['started']}`",
        f"- מודל — `{meta['model']}`", f"- גרסת הקוד — `{meta['commit']}`",
        f"- מנוע — `{meta['engine']}`", f"- הנחיות למודל — `{meta['prompt']}`",
        f"- מערך הבדיקה — `{meta['dataset']}`", f"- כלי ההערכה — `{meta['runner']}`", "",
    ]
    top3 = f"{hits}/{pos}" if pos else "n/d"
    false_alarms = f"{alarms}/{neg}" if neg else "n/d"
    summary = (f"Valides {valid}/40 | Top 3 {top3} | Fausses alertes {false_alarms}"
               f" | Sans decision {40 - valid}")
    return "\n".join(lines), csv_text.getvalue(), summary
