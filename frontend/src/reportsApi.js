// Shared by the lost and found forms. The server decides ownership and visibility.
const fields = ["report_type", "category_code", "event_start", "event_end",
  "location_kind", "location_label", "description", "private_clues"];

const validId = value => typeof value === "string" &&
  /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(value);

const httpErrors = {
  400: "upload_failed", 401: "login_required", 403: "forbidden",
  404: "not_found", 409: "already_completed", 411: "upload_failed",
  413: "photo_too_large", 422: "invalid_fields", 429: "too_many_requests",
  502: "save_unconfirmed", 503: "temporarily_unavailable",
};

function summaryOf(item) {
  const code = item?.category_code;
  if (item?.report_type !== "found" || typeof code !== "string" ||
      !/^[a-z0-9_-]{1,40}$/.test(code)) return null;
  return { report_type: "found", category_code: code };
}

async function send(path, options, expectedStatus) {
  try {
    const response = await fetch(path, {
      method: "POST", cache: "no-store", credentials: "same-origin", redirect: "error", ...options,
    });
    const result = await response.json().catch(() => null);
    if (!response.ok) {
      const code = httpErrors[response.status] ?? "save_unconfirmed";
      return { ok: false, code, fields: response.status === 422 ? result?.fields ?? {} : {} };
    }
    if (response.status !== expectedStatus || !validId(result?.report_id) ||
        typeof result.needs_more_clues !== "boolean") {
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
    .filter(k => values[k] !== undefined && values[k] !== "")
    .map(k => [k, values[k]]));
  body.append("data", JSON.stringify(data));
  if (photo != null) body.append("photo", photo, "upload");
  const result = await send("/api/reports", { body, signal }, 201);
  if (!result.ok) return result;
  const { report_id, report_type, status, match_status, needs_more_clues } = result.data;
  const expectedReminder = data.report_type === "found" &&
    !(typeof data.private_clues === "string" && data.private_clues.trim());
  if (!["lost", "found"].includes(report_type) || report_type !== data.report_type ||
      status !== "pending_match" || match_status !== "pending" ||
      needs_more_clues !== expectedReminder) {
    return { ok: false, code: "save_unconfirmed" };
  }
  const receipt = { report_id, report_type, status, match_status, needs_more_clues };
  if (report_type === "found") {
    const summary = summaryOf(result.data.summary);
    if (!summary || typeof data.category_code !== "string" || summary.category_code !== data.category_code.trim()) {
      return { ok: false, code: "save_unconfirmed" };
    }
    receipt.summary = summary;
  }
  return { ok: true, data: receipt };
}

export async function completeClues(id, private_clues, signal) {
  if (!validId(id)) return { ok: false, code: "invalid_fields" };
  const result = await send("/api/reports/" + id + "/clues", {
    headers: { "Content-Type": "application/json" }, body: JSON.stringify({ private_clues }), signal,
  }, 200);
  if (!result.ok) return result;
  if (result.data.report_id !== id || result.data.needs_more_clues !== false) {
    return { ok: false, code: "save_unconfirmed" };
  }
  return { ok: true, data: { report_id: id, needs_more_clues: false } };
}

// Use the signed-in user's own loss ID. Never send a find ID or an account ID.
export async function loadFoundSummaries(lossId, signal) {
  if (!validId(lossId)) return { ok: false, code: "invalid_fields" };
  const failed = { ok: false, code: "temporarily_unavailable" };
  try {
    const response = await fetch("/api/reports/" + lossId + "/found-summaries", {
      method: "GET", credentials: "same-origin", cache: "no-store", redirect: "error", signal,
    });
    if (response.status !== 200) {
      return [401, 403, 404, 422, 429].includes(response.status)
        ? { ok: false, code: httpErrors[response.status] } : failed;
    }
    const result = await response.json();
    if (!Array.isArray(result?.summaries)) return failed;
    const summaries = result.summaries.map(summaryOf);
    if (summaries.includes(null)) return failed;
    return { ok: true, data: { summaries } };
  } catch {
    return failed;
  }
}

// US06. Call with the current view's AbortSignal. Discard data on account change.
const unreadable = () => ({ ok: false, code: "temporarily_unavailable" });
async function readOwner(suffix, signal, parse) {
  try {
    const r = await fetch("/api/reports" + suffix, {
      method: "GET", credentials: "same-origin", cache: "no-store", redirect: "error", signal,
    });
    if (r.status !== 200) return [401, 403, 404, 422, 429].includes(r.status)
      ? { ok: false, code: httpErrors[r.status] } : unreadable();
    const data = parse(await r.json());
    return data && !signal?.aborted ? { ok: true, data } : unreadable();
  } catch {
    return unreadable();
  }
}

function card(row) {
  if (!validId(row?.report_id) || !["lost", "found"].includes(row.report_type) ||
      !["pending_match", "searching", "awaiting_return", "cancelled", "returned"].includes(row.status) ||
      !["pending", "processing", "completed", "failed"].includes(row.match_status) ||
      typeof row.category_code !== "string" || !/^[a-z0-9_-]{1,40}$/.test(row.category_code) ||
      typeof row.event_start !== "string" || !Number.isFinite(Date.parse(row.event_start))) return null;
  const { report_id, report_type, category_code, event_start, status, match_status } = row;
  return { report_id, report_type, category_code, event_start, status, match_status };
}

export function loadMyReports(signal) {
  return readOwner("", signal, payload => {
    if (!Array.isArray(payload?.reports)) return null;
    const reports = payload.reports.map(card);
    return reports.includes(null) ? null : { reports };
  });
}

export async function loadReport(id, signal) {
  if (!validId(id)) return { ok: false, code: "invalid_fields" };
  return readOwner("/" + id, signal, row => {
    const base = card(row);
    if (!base || base.report_id !== id || typeof row.needs_more_clues !== "boolean" ||
        typeof row.has_photo !== "boolean" || !Array.isArray(row.allowed_actions) ||
        !["event_end", "description", "location_label", "location_kind"]
          .every(k => row[k] === null || typeof row[k] === "string")) return null;
    const { needs_more_clues, event_end, description, location_kind, location_label, has_photo } = row;
    const permitted = base.report_type === "lost" ? "read_summaries" :
      needs_more_clues ? "complete_clues" : null;
    const allowed_actions = ["pending_match", "searching"].includes(base.status) &&
      permitted && row.allowed_actions.includes(permitted) ? [permitted] : [];
    return { ...base, needs_more_clues, event_end, description, location_kind, location_label,
      has_photo, allowed_actions };
  });
}

// A reference only identifies a report. Ownership is verified on every GET by the server.
export async function loadOwnReport(reference, signal, expectedType) {
  if (!validId(reference)) return { ok: false, code: "invalid_fields" };
  const id = reference.toLowerCase();
  const failed = { ok: false, code: "temporarily_unavailable" };
  try {
    const response = await fetch("/api/reports/" + id, {
      method: "GET", credentials: "same-origin", cache: "no-store", redirect: "error", signal,
    });
    if (response.status !== 200) {
      return [401, 403, 404, 422, 429].includes(response.status)
        ? { ok: false, code: httpErrors[response.status] } : failed;
    }
    const report = await response.json();
    const { report_id, report_type, category_code, event_start, event_end, description,
      location_kind, location_label, status, has_photo, needs_more_clues } = report;
    const date = value => typeof value === "string" && Number.isFinite(Date.parse(value));
    const text = value => value == null || typeof value === "string";
    if (id !== report_id || !["lost", "found"].includes(report_type) ||
        (expectedType && report_type !== expectedType) ||
        typeof category_code !== "string" || !/^[a-z0-9_-]{1,40}$/.test(category_code) ||
        !date(event_start) || (event_end != null && (!date(event_end) || Date.parse(event_end) < Date.parse(event_start))) ||
        !text(description) || !text(location_label) ||
        !["unknown", "approximate", "known"].includes(location_kind) ||
        typeof has_photo !== "boolean" || typeof status !== "string" || typeof needs_more_clues !== "boolean") return failed;
    const data = { report_id, report_type, category_code, event_start, event_end, description,
      location_kind, location_label, status, has_photo, needs_more_clues };
    if (report_type === "found") {
      const summary = summaryOf(report.summary);
      if (!summary || summary.category_code !== category_code) return failed;
      data.summary = summary;
    }
    return { ok: true, data };
  } catch {
    return failed;
  }
}

// J08. An approved reason is independent of the older found-summaries list.
// Accept only the reviewed sentence for a known category. Never render raw model text.
const reasonCategories = new Map([["bags", "תיקים"], ["keys", "מפתחות"], ["electronics", "אלקטרוניקה"]]);
export async function loadMatchReasons(lossId, signal) {
  if (!validId(lossId)) return { ok: false, code: "invalid_fields" };
  return readOwner("/" + lossId + "/match-reasons", signal, payload => {
    if (!Array.isArray(payload?.suggestions)) return null;
    const suggestions = [];
    for (const item of payload.suggestions) {
      const card = summaryOf(item);
      const label = card && reasonCategories.get(card.category_code);
      if (!label || item.reason_he !== `שני הדיווחים שייכים לקטגוריית ${label}.`) return null;
      suggestions.push({ ...card, reason_he: item.reason_he });
    }
    return { suggestions };
  });
}
