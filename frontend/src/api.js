// Only these two public lists are read from the backend.
export const paths = {
  types: "/api/report-types",
  categories: "/api/categories",
};

const hasText = (value) => typeof value === "string" && value.trim() !== "";

export function checkRows(path, rows) {
  if (!Array.isArray(rows) || rows.length === 0) {
    throw new Error("Empty list");
  }
  const seen = new Set();
  for (const row of rows) {
    if (!hasText(row?.code) || !hasText(row.label_he) || seen.has(row.code)) {
      throw new Error("Missing or duplicate label");
    }
    seen.add(row.code);
  }
  if (path === paths.types) {
    if (!seen.has("found") || !seen.has("lost") ||
        rows.some((row) => !hasText(row.description_he))) {
      throw new Error("Incomplete report types");
    }
    // The API sorts alphabetically. Show the lost action first in the RTL UI.
    return [...rows].sort((a, b) => Number(b.code === "lost") - Number(a.code === "lost"));
  }
  return rows;
}

export async function loadOptions(path, signal, origin = "") {
  const response = await fetch(origin + path, { signal, cache: "no-store" });
  if (!response.ok) throw new Error("HTTP " + response.status);
  return checkRows(path, await response.json());
}
