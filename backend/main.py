import os

import httpx
from fastapi import FastAPI, HTTPException

app = FastAPI(title="LostLink")
supabase_url = os.environ["SUPABASE_URL"].rstrip("/")
publishable_key = os.environ["SUPABASE_PUBLISHABLE_KEY"]


@app.get("/api/categories")
def list_categories():
    try:
        response = httpx.get(
            f"{supabase_url}/rest/v1/item_categories",
            headers={"apikey": publishable_key},
            params={"select": "code,label_he", "order": "code.asc"},
            timeout=10,
        )
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as error:
        raise HTTPException(502, "Lecture des catégories impossible.") from error