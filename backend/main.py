import os

import httpx
from fastapi import FastAPI, HTTPException

from logout import create_logout_router
from match_reasons_api import create_match_reasons_router
from registration import create_registration_router
from reports import create_reports_router
from session_access import SessionAccess

app = FastAPI(title="LostLink")

supabase_url = os.environ["SUPABASE_URL"].rstrip("/")
publishable_key = os.environ["SUPABASE_PUBLISHABLE_KEY"]

# Pass this same instance to every router that handles private data.
access = SessionAccess(supabase_url, publishable_key)
app.include_router(create_registration_router(access))
app.include_router(create_logout_router(access))
app.include_router(create_reports_router(access))
app.include_router(create_match_reasons_router(access))


def read_labels(table: str, columns: str):
    try:
        response = httpx.get(
            f"{supabase_url}/rest/v1/{table}",
            headers={"apikey": publishable_key},
            params={"select": columns, "order": "code.asc"},
            timeout=10,
        )
        response.raise_for_status()
        rows = response.json()

        if not isinstance(rows, list):
            raise ValueError("Unexpected response from Supabase")

        return rows

    except (httpx.HTTPError, ValueError) as error:
        raise HTTPException(
            502, "Lecture des données impossible."
        ) from error


@app.get("/api/categories")
def list_categories():
    return read_labels("item_categories", "code,label_he")


@app.get("/api/report-types")
def list_report_types():
    return read_labels(
        "report_types",
        "code,label_he,description_he"
    )
