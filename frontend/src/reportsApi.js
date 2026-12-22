// Shared by the lost and found forms. Send the browser session, never a user ID.
const fields = ["report_type", "category_code", "event_start", "event_end",
  "location_kind", "location_label", "description", "private_clues"];

async function send(path, options) {
  try {
    const response = await fetch(path, {
      method: "POST", cache: "no-store", credentials: "same-origin", ...options,
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
      const code = ({
        400: "upload_failed", 401: "login_required", 403: "forbidden",
        404: "not_found", 409: "already_completed", 411: "upload_failed",
        413: "photo_too_large", 422: "invalid_fields", 429: "too_many_requests",
        502: "save_unconfirmed", 503: "temporarily_unavailable",
      })[response.status] ?? "save_unconfirmed";
      return { ok: false, code, fields: response.status === 422 ? result?.fields ?? {} : {} };
    }
    if (!result?.report_id || typeof result.needs_more_clues !== "boolean") {
      return { ok: false, code: "save_unconfirmed" };
    }
    return { ok: true, data: result };
  } catch {
    // A timeout could occur after a successful commit. No automatic retry.
    return { ok: false, code: "save_unconfirmed" };
  }
}

export async function saveReport(values, photo = null, signal) {
  const body = new FormData();
  const data = Object.fromEntries(fields
    .filter((k) => values[k] !== undefined && values[k] !== "")
    .map((k) => [k, values[k]]));
  body.append("data", JSON.stringify(data));
  if (photo != null) body.append("photo", photo, "upload");
  const result = await send("/api/reports", { body, signal });
  if (!result.ok) return result;
  const { report_id, report_type, status, match_status, needs_more_clues } = result.data;
  if (report_type !== values.report_type || status !== "pending_match" || match_status !== "pending") {
    return { ok: false, code: "save_unconfirmed" };
  }
  return { ok: true, data: { report_id, report_type, status, match_status, needs_more_clues } };
}

export async function completeClues(id, private_clues, signal) {
  const result = await send("/api/reports/" + encodeURIComponent(id) + "/clues", {
    headers: { "Content-Type": "application/json" }, body: JSON.stringify({ private_clues }), signal,
  });
  if (!result.ok) return result;
  if (result.data.report_id !== id || result.data.needs_more_clues !== false) {
    return { ok: false, code: "save_unconfirmed" };
  }
  return { ok: true, data: { report_id: id, needs_more_clues: false } };
}
