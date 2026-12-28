"""US08 / J08. Project the private result of ll_match_reasons into public fields.

Only migration 007 can decide which pairs this user may see. Never call this
formatter on a list of unapproved comparisons or on the output of Gemini.
"""
from uuid import UUID

# Reviewed labels from the project's item_categories. No dynamic label, quote,
# model output, location or description is interpolated into the explanation.
_CATEGORIES = {
    "bags": "תיקים",
    "keys": "מפתחות",
    "electronics": "אלקטרוניקה",
}


def reason_response(result: dict, loss_id: UUID) -> dict:
    """Build one independent card per authorized pair, without a cross-account ID."""
    if not isinstance(result, dict) or result.get("loss_id") != str(loss_id):
        raise ValueError("invalid_loss")
    category = result.get("loss_category")
    rows = result.get("summaries")
    if not isinstance(category, str) or not category or not isinstance(rows, list):
        raise ValueError("invalid_summaries")

    # Validate the entire answer before emitting any card. Only the category
    # shared by both reports is an approved fact for the sentence in Sprint 2.
    for row in rows:
        if (not isinstance(row, dict) or row.get("report_type") != "found"
                or row.get("category_code") != category):
            raise ValueError("invalid_pair")

    label = _CATEGORIES.get(category)
    if not label:
        return {"suggestions": []}
    return {"suggestions": [
        {"report_type": "found", "category_code": category,
         "reason_he": f"שני הדיווחים שייכים לקטגוריית {label}."}
        for _ in rows
    ]}
