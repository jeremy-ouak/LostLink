import React, { useEffect, useRef, useState } from "react";
import { AlertCircle, CheckCircle2, FileImage, LoaderCircle, X } from "lucide-react";
import { completeClues, saveReport } from "./reportsApi.js";

const MAX_PHOTO = 3 * 1024 * 1024;
const messages = {
  login_required: "פג תוקף החיבור. התחברו מחדש ונסו שוב.",
  forbidden: "הבקשה נדחתה. רעננו את הדף ונסו שוב.",
  photo_too_large: "התמונה גדולה מדי. בחרו תמונה עד 3 MiB.",
  upload_failed: "העלאת הקובץ נכשלה. בדקו את התמונה ונסו שוב.",
  too_many_requests: "נשלחו בקשות רבות מדי. המתינו מעט ונסו שוב.",
  temporarily_unavailable: "השירות אינו זמין כרגע. נסו שוב מאוחר יותר.",
  save_unconfirmed: "לא ניתן לאשר אם הדיווח נשמר. בדקו את הדיווחים שלכם לפני ניסיון נוסף כדי למנוע כפילות.",
  already_completed: "הסימנים כבר הושלמו.",
  not_found: "לא ניתן למצוא את הדיווח בחשבון הזה.",
};

const fieldMessages = {
  description: "יש להזין תיאור או לצרף תמונה.",
  category_code: "בחרו קטגוריה תקינה.",
  event_start: "יש לבחור מועד.",
  event_end: "מועד הסיום חייב להיות אחרי מועד ההתחלה.",
  location_kind: "בחרו אפשרות מקום תקינה.",
  location_label: "יש לפרט את המקום.",
  photo: "קובץ התמונה אינו תקין. בחרו JPEG או PNG.",
  data: "חלק מהנתונים אינם תקינים. בדקו את השדות ונסו שוב.",
};

function toIso(value) {
  return value ? new Date(value).toISOString() : undefined;
}

export default function ReportForm({ type, category, onBack }) {
  const isFound = type.code === "found";
  const [description, setDescription] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [locationKind, setLocationKind] = useState(isFound ? "known" : "unknown");
  const [locationLabel, setLocationLabel] = useState("");
  const [privateClues, setPrivateClues] = useState("");
  const [photo, setPhoto] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});
  const [saved, setSaved] = useState(null);
  const [clueBusy, setClueBusy] = useState(false);
  const [clueError, setClueError] = useState("");
  const [clueDone, setClueDone] = useState(false);
  const [details, setDetails] = useState(null);
  const [detailsBusy, setDetailsBusy] = useState(false);
  const [detailsError, setDetailsError] = useState("");
  const [showDetails, setShowDetails] = useState(false);
  const fileRef = useRef(null);

  useEffect(() => {
    setDescription(""); setStart(""); setEnd(""); setLocationLabel("");
    setPrivateClues(""); setPhoto(null); setSaved(null); setError("");
    setFieldErrors({}); setClueDone(false); setClueError("");
    setDetails(null); setDetailsError(""); setShowDetails(false);
    setLocationKind(isFound ? "known" : "unknown");
  }, [type.code, category.code, isFound]);

  function choosePhoto(file) {
    setFieldErrors(previous => ({ ...previous, photo: "" }));
    if (!file) { setPhoto(null); return; }
    if (!["image/jpeg", "image/png"].includes(file.type)) {
      setPhoto(null);
      if (fileRef.current) fileRef.current.value = "";
      setFieldErrors(previous => ({ ...previous, photo: fieldMessages.photo }));
      return;
    }
    if (file.size > MAX_PHOTO) {
      setPhoto(null);
      if (fileRef.current) fileRef.current.value = "";
      setFieldErrors(previous => ({ ...previous, photo: "התמונה גדולה מ־3 MiB." }));
      return;
    }
    setPhoto(file);
  }

  async function submit(event) {
    event.preventDefault();
    setError("");
    const nextErrors = {};
    if (!description.trim() && !photo) nextErrors.description = fieldMessages.description;
    if (!start) nextErrors.event_start = "יש לבחור מועד.";
    if (end && start && new Date(end) < new Date(start)) nextErrors.event_end = fieldMessages.event_end;
    if (locationKind === "unknown" && isFound) nextErrors.location_kind = "בדיווח מציאה יש לציין מקום ידוע או משוער.";
    if (locationKind !== "unknown" && !locationLabel.trim()) nextErrors.location_label = fieldMessages.location_label;
    if (photo && (!["image/jpeg", "image/png"].includes(photo.type) || photo.size > MAX_PHOTO)) nextErrors.photo = fieldMessages.photo;
    setFieldErrors(nextErrors);
    if (Object.keys(nextErrors).length) return;

    setBusy(true);
    const values = {
      report_type: type.code,
      category_code: category.code,
      description: description.trim() || undefined,
      event_start: toIso(start),
      event_end: toIso(end),
      location_kind: locationKind,
      location_label: locationKind === "unknown" ? undefined : locationLabel.trim(),
      private_clues: isFound ? privateClues.trim() || undefined : undefined,
    };
    const result = await saveReport(values, photo);
    setBusy(false);
    if (!result.ok) {
      if (result.code === "invalid_fields") {
        const mapped = {};
        for (const [key, value] of Object.entries(result.fields || {})) mapped[key] = fieldMessages[key] || `יש לתקן את השדה (${key}).`;
        setFieldErrors(mapped);
      } else setError(messages[result.code] || "שמירת הדיווח נכשלה. בדקו את הפרטים ונסו שוב.");
      return;
    }
    setSaved(result.data);
  }

  async function revealDetails() {
    setShowDetails(true);
    if (details || detailsBusy) return;
    setDetailsBusy(true); setDetailsError("");
    try {
      const response = await fetch(`/api/reports/${encodeURIComponent(saved.report_id)}`, {
        method: "GET", credentials: "same-origin", cache: "no-store",
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(response.status === 401 ? messages.login_required : messages.not_found);
      if (body.report_id !== saved.report_id || body.report_type !== type.code) throw new Error(messages.save_unconfirmed);
      setDetails(body);
    } catch (err) {
      setDetailsError(err.message || "לא ניתן לטעון את פרטי הדיווח.");
    } finally { setDetailsBusy(false); }
  }

  async function submitClues(event) {
    event.preventDefault();
    if (!privateClues.trim()) { setClueError("יש להזין סימן זיהוי לפני השליחה."); return; }
    setClueBusy(true); setClueError("");
    const result = await completeClues(saved.report_id, privateClues.trim());
    setClueBusy(false);
    if (result.ok) setClueDone(true);
    else setClueError(messages[result.code] || "לא ניתן לשמור את הסימנים כרגע.");
  }

  if (saved) return <section className="report-panel" aria-live="polite">
    <div className="report-success"><CheckCircle2 size={28} aria-hidden="true" />
      <div><h3>הדיווח נשמר בהצלחה</h3><p>נשמר, ממתין להתאמה. עדיין אין פירוש הדבר שנמצאה התאמה.</p></div>
    </div>
    <p className="report-meta">מספר דיווח: <bdi dir="ltr">{saved.report_id}</bdi></p>
    <button type="button" className="report-details-link" onClick={revealDetails}>הצגת פרטי הדיווח האישי</button>
    {showDetails && <div className="report-details" aria-live="polite">
      {detailsBusy && <p>טוענים את פרטי הדיווח…</p>}
      {detailsError && <p className="field-error" role="alert">{detailsError}</p>}
      {details && <dl>
        <dt>סוג הדיווח</dt><dd>{isFound ? "מציאה" : "אובדן"}</dd>
        <dt>קטגוריה</dt><dd>{category.label_he}</dd>
        <dt>תיאור</dt><dd>{details.description || "לא נמסר תיאור"}</dd>
        <dt>מועד</dt><dd>{new Date(details.event_start).toLocaleString("he-IL")}</dd>
        <dt>מקום</dt><dd>{details.location_kind === "unknown" ? "לא ידוע" : details.location_label}</dd>
        <dt>תמונה</dt><dd>{details.has_photo ? "צורפה תמונה" : "לא צורפה תמונה"}</dd>
        <dt>מצב</dt><dd>ממתין להתאמה</dd>
      </dl>}
    </div>}
    {isFound && saved.needs_more_clues && !clueDone && <form className="clue-form" onSubmit={submitClues}>
      <h3>השלמת סימני זיהוי</h3>
      <p>כדי שניתן יהיה לאמת בעלות, יש להוסיף סימן זיהוי. המידע הזה נשמר בנפרד ואינו מוצג בתקציר הדיווח.</p>
      <label htmlFor="private-clues">סימני זיהוי חסויים</label>
      <textarea id="private-clues" rows="3" maxLength="1000" value={privateClues} onChange={e => setPrivateClues(e.target.value)} />
      {clueError && <p className="field-error" role="alert">{clueError}</p>}
      <button className="report-submit" disabled={clueBusy}>{clueBusy ? "שומרים…" : "שמירת סימני הזיהוי"}</button>
    </form>}
    {isFound && (clueDone || !saved.needs_more_clues) && <p className="report-note">סימני הזיהוי נשמרו בנפרד.</p>}
    <button type="button" className="report-secondary" onClick={onBack}>חזרה לבחירת הדיווח</button>
  </section>;

  return <section className="report-panel" aria-labelledby="report-form-title">
    <div className="report-heading"><div><h3 id="report-form-title">{isFound ? "טופס דיווח על חפץ שנמצא" : "טופס דיווח על חפץ שאבד"}</h3>
      <p>{category.label_he} · מלאו את הפרטים הידועים. אפשר לדווח באמצעות טקסט, תמונה או שניהם.</p></div>
      <button type="button" className="report-secondary" onClick={onBack}>חזרה</button>
    </div>
    <form onSubmit={submit} noValidate>
      <label htmlFor="report-description">תיאור החפץ {!photo && <span aria-hidden="true">*</span>}</label>
      <textarea id="report-description" rows="3" maxLength="2000" value={description} onChange={e => setDescription(e.target.value)} placeholder="צבע, מאפיינים וסימנים כלליים…" />
      {fieldErrors.description && <p className="field-error">{fieldErrors.description}</p>}

      <div className="report-grid">
        <div><label htmlFor="report-start">מתי {isFound ? "נמצא" : "אבד"}? *</label>
          <input id="report-start" type="datetime-local" value={start} onChange={e => setStart(e.target.value)} />
          {fieldErrors.event_start && <p className="field-error">{fieldErrors.event_start}</p>}
        </div>
        <div><label htmlFor="report-end">מועד סיום (לא חובה)</label>
          <input id="report-end" type="datetime-local" value={end} onChange={e => setEnd(e.target.value)} />
          {fieldErrors.event_end && <p className="field-error">{fieldErrors.event_end}</p>}
        </div>
      </div>

      <fieldset><legend>מה ידוע על המקום? *</legend>
        <div className="report-radios">
          <label><input type="radio" name="location-kind" checked={locationKind === "known"} onChange={() => setLocationKind("known")} /> מקום ידוע</label>
          <label><input type="radio" name="location-kind" checked={locationKind === "approximate"} onChange={() => setLocationKind("approximate")} /> מקום משוער</label>
          {!isFound && <label><input type="radio" name="location-kind" checked={locationKind === "unknown"} onChange={() => setLocationKind("unknown")} /> המקום אינו ידוע</label>}
        </div>
        {locationKind !== "unknown" && <><label htmlFor="report-location">תיאור המקום *</label>
          <input id="report-location" value={locationLabel} maxLength="200" onChange={e => setLocationLabel(e.target.value)} placeholder="למשל: ליד הספרייה" />
          {fieldErrors.location_label && <p className="field-error">{fieldErrors.location_label}</p>}</>}
        {fieldErrors.location_kind && <p className="field-error">{fieldErrors.location_kind}</p>}
      </fieldset>

      <div className="report-file"><label htmlFor="report-photo"><FileImage size={19} aria-hidden="true" /> תמונה (JPEG או PNG, עד 3 MiB)</label>
        <input ref={fileRef} id="report-photo" type="file" accept="image/jpeg,image/png" onChange={e => choosePhoto(e.target.files?.[0] || null)} />
        {photo && <div className="selected-file"><span>{photo.name}</span><button type="button" aria-label="הסרת התמונה" onClick={() => { setPhoto(null); if (fileRef.current) fileRef.current.value = ""; }}><X size={17} /></button></div>}
        {fieldErrors.photo && <p className="field-error">{fieldErrors.photo}</p>}
      </div>

      {isFound && <div><label htmlFor="report-clues">סימני זיהוי חסויים (לא חובה בשלב זה)</label>
        <textarea id="report-clues" rows="2" maxLength="1000" value={privateClues} onChange={e => setPrivateClues(e.target.value)} placeholder="פרט שרק בעל החפץ צפוי לדעת…" />
        <p className="report-note">הסימנים אינם מופיעים בתקציר הפומבי. אם לא תמלאו אותם עכשיו, תתבקשו להשלים אותם לאחר השמירה.</p>
      </div>}

      {error && <p className="report-error" role="alert"><AlertCircle size={18} />{error}</p>}
      <button className="report-submit" disabled={busy}>{busy ? <><LoaderCircle className="spin" size={18} /> שולחים את הדיווח…</> : "שמירת הדיווח"}</button>
      <p className="report-note">הדיווח משויך לחשבון המחובר. אין לשלוח פרטים מזהים או סיסמאות.</p>
    </form>
  </section>;
}
