import React, { useEffect, useRef, useState } from "react";
import { AlertCircle, FileImage, LoaderCircle, X } from "lucide-react";
import { saveReport } from "./reportsApi.js";

import { messages, photoError, prepareReport, serverErrors } from "./reportFields.js";

export default function ReportForm({ type, category, onBack, onSaved, onBusy }) {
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
  const fileRef = useRef(null);
  const request = useRef(null);

  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    setFieldErrors(previous => ({ ...previous, category_code: "" }));
  }, [category.code]);

  function choosePhoto(file) {
    setPhoto(file);
    const issue = photoError(file);
    setFieldErrors(previous => ({ ...previous, photo: issue }));
    setError("");
    if (!file && fileRef.current) fileRef.current.value = "";
  }

  async function submit(event) {
    event.preventDefault();
    if (request.current) return;
    setError("");
    const { values, errors } = prepareReport({
      type: type.code, category: category.code, description, start, end,
      locationKind, locationLabel, privateClues, photo, rejectedPhoto: fieldErrors.photo,
    });
    setFieldErrors(errors || {});
    if (errors) return;

    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    onBusy(true);
    const timer = setTimeout(() => controller.abort(), 30000);
    try {
      const result = await saveReport(values, photo, controller.signal);
      if (!result.ok) {
        if (result.code === "invalid_fields") {
          const mapped = serverErrors(result.fields);
          if ((mapped.location_label && locationKind === "unknown") ||
              (mapped.private_clues && !isFound)) mapped.data = serverErrors().data;
          setFieldErrors(mapped);
        } else if (photo && ["photo_too_large", "upload_failed"].includes(result.code)) {
          setFieldErrors({ photo: messages[result.code] });
        } else {
          setError(result.code);
        }
        return;
      }
      onSaved(result.data);
    } finally {
      clearTimeout(timer);
      request.current = null;
      setBusy(false);
      onBusy(false);
    }
  }

  return <section className="report-panel" aria-labelledby="report-form-title">
    <div className="report-heading"><div><h3 id="report-form-title">{isFound ? "טופס דיווח על חפץ שנמצא" : "טופס דיווח על חפץ שאבד"}</h3>
      <p>{category.label_he} · מלאו את הפרטים הידועים. אפשר לדווח באמצעות טקסט, תמונה או שניהם.</p></div>
      <button type="button" className="report-secondary" disabled={busy} onClick={onBack}>חזרה</button>
    </div>
    <form onSubmit={submit} noValidate autoComplete="off" inert={busy}>
      {fieldErrors.category_code && <p className="field-error" role="alert">{fieldErrors.category_code}</p>}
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
        {photo && <div className="selected-file"><span>{photo.name}</span><button type="button" aria-label="הסרת התמונה" onClick={() => choosePhoto(null)}><X size={17} /></button></div>}
        {fieldErrors.photo && <p className="field-error">{fieldErrors.photo}</p>}
      </div>

      {isFound && <div><label htmlFor="report-clues">סימני זיהוי חסויים (לא חובה בשלב זה)</label>
        <textarea id="report-clues" rows="2" maxLength="1000" value={privateClues} onChange={e => setPrivateClues(e.target.value)} placeholder="פרט שרק בעל החפץ צפוי לדעת…" />
        {fieldErrors.private_clues && <p className="field-error" role="alert">{fieldErrors.private_clues}</p>}
        <p className="report-note">הסימנים אינם מופיעים בתקציר המאושר. אם לא תמלאו אותם עכשיו, תתבקשו להשלים אותם לאחר השמירה.</p>
      </div>}

      {fieldErrors.data && <p className="field-error" role="alert">{fieldErrors.data}</p>}
      {error && <p className="report-error" role="alert"><AlertCircle size={18} />
        {messages[error] || messages.save_unconfirmed}
        {error === "login_required" && <a href="/login">כניסה</a>}
      </p>}
      <button className="report-submit" disabled={busy}>{busy ? <><LoaderCircle className="spin" size={18} /> שולחים את הדיווח…</> : "שמירת הדיווח"}</button>
      <p className="report-note">הדיווח משויך לחשבון המחובר. אין לשלוח פרטים מזהים או סיסמאות.</p>
    </form>
  </section>;
}
