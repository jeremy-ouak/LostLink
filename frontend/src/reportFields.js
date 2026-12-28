// Client-side guidance only. The server still validates the content and image.
export const fieldMessages = {
  description: "יש להזין תיאור או לצרף תמונה.",
  category_code: "בחרו קטגוריה תקינה.",
  event_start: "יש לבחור מועד.",
  event_end: "מועד הסיום לא יכול לקדום למועד ההתחלה.",
  location_kind: "בחרו אפשרות מקום תקינה.",
  location_label: "יש לפרט את המקום.",
  private_clues: "בדקו את סימני הזיהוי ונסו שוב.",
  photo: "קובץ התמונה אינו תקין. בחרו JPEG או PNG.",
  data: "חלק מהנתונים אינם תקינים. בדקו את השדות ונסו שוב.",
};

export const messages = {
  login_required: "פג תוקף החיבור. התחברו מחדש ונסו שוב.",
  forbidden: "הבקשה נדחתה. רעננו את הדף ונסו שוב.",
  photo_too_large: "התמונה גדולה מדי. בחרו תמונה עד 3 MiB.",
  upload_failed: "העלאת הקובץ נכשלה. בדקו את התמונה ונסו שוב.",
  too_many_requests: "נשלחו בקשות רבות מדי. המתינו מעט ונסו שוב.",
  temporarily_unavailable: "השירות אינו זמין כרגע. נסו שוב מאוחר יותר.",
  save_unconfirmed: "לא ניתן לאשר אם הדיווח נשמר. בדקו את הדיווחים שלכם לפני ניסיון נוסף כדי למנוע כפילות.",
  already_completed: "הסימנים כבר הושלמו.",
  not_found: "לא ניתן למצוא את הדיווח בחשבון הזה.",
  invalid_fields: "בדקו שמספר הדיווח שהזנתם תקין.",
};

export function photoError(file) {
  if (!file) return "";
  if (!["image/jpeg", "image/png"].includes(file.type) || !file.size) return fieldMessages.photo;
  return file.size > 3 * 1024 * 1024 ? "התמונה גדולה מ־3 MiB." : "";
}

export function serverErrors(fields) {
  const errors = {};
  for (const key of Object.keys(fields ?? {})) {
    const field = Object.hasOwn(fieldMessages, key) ? key : "data";
    errors[field] = fieldMessages[field];
  }
  return Object.keys(errors).length ? errors : { data: fieldMessages.data };
}

export function prepareReport({ type, category, description, start, end, locationKind,
  locationLabel, privateClues, photo, rejectedPhoto }) {
  const errors = {};
  const imageError = photoError(photo) || rejectedPhoto;
  if (imageError) errors.photo = imageError;
  if (!description.trim() && !photo) errors.description = fieldMessages.description;
  if (!start || !Number.isFinite(Date.parse(start))) errors.event_start = fieldMessages.event_start;
  if (end && (!Number.isFinite(Date.parse(end)) || Date.parse(end) < Date.parse(start))) {
    errors.event_end = fieldMessages.event_end;
  }
  if (locationKind === "unknown" && type === "found") {
    errors.location_kind = "בדיווח מציאה יש לציין מקום ידוע או משוער.";
  } else if (locationKind !== "unknown" && !locationLabel.trim()) {
    errors.location_label = fieldMessages.location_label;
  }
  if (Object.keys(errors).length) return { errors };
  return { values: {
    report_type: type, category_code: category,
    description: description.trim() || undefined,
    event_start: new Date(start).toISOString(),
    event_end: end ? new Date(end).toISOString() : undefined,
    location_kind: locationKind,
    location_label: locationKind === "unknown" ? undefined : locationLabel.trim(),
    private_clues: type === "found" ? privateClues.trim() || undefined : undefined,
  }};
}
