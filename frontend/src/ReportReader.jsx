import React, { useEffect, useRef, useState } from "react";
import { CheckCircle2 } from "lucide-react";
import { completeClues, loadFoundSummaries, loadOwnReport } from "./reportsApi.js";
import { messages } from "./reportFields.js";

const statuses = new Map([
  ["pending_match", "ממתין להתאמה"], ["searching", "חיפוש פעיל"],
  ["awaiting_return", "בהמתנה לאישור החזרה"], ["cancelled", "בוטל"], ["returned", "ההחזרה הושלמה"],
]);
const categoryName = (categories, code) =>
  categories.find(row => row.code === code)?.label_he || "קטגוריה לא זמינה";

// Never keep a previous private answer while refreshing, changing reference or leaving.
function usePrivateRead() {
  const request = useRef(null);
  const [result, setResult] = useState(null);
  function cancel() {
    request.current?.abort();
    request.current = null;
  }
  useEffect(() => cancel, []);
  function clear() {
    cancel();
    setResult(null);
  }
  async function read(load) {
    cancel();
    const controller = new AbortController();
    request.current = controller;
    setResult({ loading: true });
    const timer = setTimeout(() => controller.abort(), 15000);
    try {
      const response = await load(controller.signal);
      if (request.current === controller) setResult(response);
    } finally {
      clearTimeout(timer);
      if (request.current === controller) request.current = null;
    }
  }
  return { result, read, clear };
}

function Failure({ code }) {
  return <p className="field-error" role="alert">
    {messages[code] || messages.temporarily_unavailable}
    {code === "login_required" && <> <a href="/login">כניסה</a></>}
  </p>;
}

// This component only receives the projected summary, never a private report.
function Summary({ item, categories }) {
  return <p className="report-summary">מציאה · {categoryName(categories, item.category_code)}</p>;
}

function AuthorizedSummaries({ lossId, categories }) {
  const { result, read } = usePrivateRead();
  return <div className="found-summaries" aria-live="polite">
    <button type="button" className="report-secondary" disabled={result?.loading}
      onClick={() => read(signal => loadFoundSummaries(lossId, signal))}>
      הצגת תקצירי מציאות שאושרו לדיווח זה
    </button>
    {result?.loading && <p>טוענים את התקצירים…</p>}
    {result?.code && <Failure code={result.code} />}
    {result?.ok && (result.data.summaries.length
      ? result.data.summaries.map((item, i) => <Summary key={i} item={item} categories={categories} />)
      : <p>אין תקצירים זמינים לדיווח זה.</p>)}
  </div>;
}

function Clues({ report, onBusy }) {
  const [text, setText] = useState("");
  const [done, setDone] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const request = useRef(null);
  useEffect(() => () => request.current?.abort(), []);

  async function submitClues(event) {
    event.preventDefault();
    if (request.current) return;
    if (!text.trim()) { setError("empty"); return; }
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    onBusy(true);
    setError("");
    const timer = setTimeout(() => controller.abort(), 20000);
    try {
      const answer = await completeClues(report.report_id, text.trim(), controller.signal);
      if (answer.ok) {
        setDone(true);
        setText("");
      } else setError(answer.code);
    } finally {
      clearTimeout(timer);
      request.current = null;
      setBusy(false);
      onBusy(false);
    }
  }

  if (done || !report.needs_more_clues) return <p className="report-note">סימני הזיהוי נשמרו בנפרד.</p>;
  return <form className="clue-form" autoComplete="off" onSubmit={submitClues}>
    <h3>השלמת סימני זיהוי</h3>
    <p>כדי שניתן יהיה לאמת בעלות, יש להוסיף סימן זיהוי. המידע הזה נשמר בנפרד ואינו מוצג בתקציר הדיווח.</p>
    <label htmlFor="private-clues">סימני זיהוי חסויים</label>
    <textarea id="private-clues" rows="3" maxLength="1000" value={text} disabled={busy}
      onChange={e => setText(e.target.value)} />
    {error === "empty" || error === "invalid_fields"
      ? <p className="field-error" role="alert">יש להזין סימן זיהוי לפני השליחה.</p>
      : error && <Failure code={error} />}
    <button className="report-submit" disabled={busy || error === "already_completed"}>
      {busy ? "שומרים…" : "שמירת סימני הזיהוי"}
    </button>
  </form>;
}

function ReportDetails({ result, categories, reopened = false, onBusy }) {
  if (!result) return null;
  if (result.loading) return <p role="status">טוענים את פרטי הדיווח…</p>;
  if (!result.ok) return <Failure code={result.code} />;
  const details = result.data;
  const found = details.report_type === "found";
  return <div className="report-details" aria-live="polite" data-screen="S04">
    <dl>
      <dt>סוג הדיווח</dt><dd>{found ? "מציאה" : "אובדן"}</dd>
      <dt>קטגוריה</dt><dd>{categoryName(categories, details.category_code)}</dd>
      <dt>תיאור</dt><dd>{details.description || "לא נמסר תיאור"}</dd>
      <dt>מועד</dt><dd>{new Date(details.event_start).toLocaleString("he-IL")}</dd>
      {details.event_end && <><dt>מועד סיום</dt><dd>{new Date(details.event_end).toLocaleString("he-IL")}</dd></>}
      <dt>מקום</dt><dd>{details.location_kind === "unknown" ? "לא ידוע" : details.location_label}</dd>
      <dt>תמונה</dt><dd>{details.has_photo ? "צורפה תמונה" : "לא צורפה תמונה"}</dd>
      <dt>מצב</dt><dd>{statuses.get(details.status) || "מצב לא זמין"}</dd>
    </dl>
    {!found && <AuthorizedSummaries lossId={details.report_id} categories={categories} />}
    {found && reopened && <>
      <Summary item={details.summary} categories={categories} />
      <Clues report={details} onBusy={onBusy} />
    </>}
  </div>;
}

export function ReportReceipt({ saved, categories, onBack, onBusy, busy }) {
  const { result, read } = usePrivateRead();
  const found = saved.report_type === "found";
  return <section className="report-panel" aria-live="polite">
    <div className="report-success"><CheckCircle2 size={28} aria-hidden="true" />
      <div><h3>הדיווח נשמר בהצלחה</h3><p>נשמר, ממתין להתאמה. עדיין אין פירוש הדבר שנמצאה התאמה.</p></div>
    </div>
    <p className="report-meta">מספר דיווח: <bdi dir="ltr">{saved.report_id}</bdi></p>
    <p className="report-note">העתיקו את המספר ושמרו אותו לעצמכם. לפתיחה חוזרת בחרו ״פתיחת דיווח לפי מספר״ במסך הראשי.</p>
    {found && <Summary item={saved.summary} categories={categories} />}
    <button type="button" className="report-details-link" disabled={result?.loading || busy}
      onClick={() => read(signal => loadOwnReport(saved.report_id, signal, saved.report_type))}>הצגת פרטי הדיווח האישי</button>
    <ReportDetails result={result} categories={categories} />
    {found && <Clues report={saved} onBusy={onBusy} />}
    <div><button type="button" className="report-secondary" onClick={onBack} disabled={busy}>חזרה לבחירת הדיווח</button></div>
  </section>;
}

export function ReportLookup({ categories, busy, onBusy }) {
  const [reference, setReference] = useState("");
  const { result, read, clear } = usePrivateRead();
  return <details className="report-panel report-lookup" onToggle={e => {
    if (!e.currentTarget.open && !busy) { clear(); setReference(""); }
  }}>
    <summary onClick={e => { if (busy) e.preventDefault(); }}>פתיחת דיווח לפי מספר</summary>
    <form autoComplete="off" onSubmit={e => {
      e.preventDefault();
      if (!busy) read(signal => loadOwnReport(reference.trim(), signal));
    }}>
      <label htmlFor="report-reference">מספר הדיווח מהאישור שקיבלתם</label>
      <div className="lookup-fields">
        <input id="report-reference" dir="ltr" autoComplete="off" spellCheck={false} disabled={busy}
          value={reference} onChange={e => { clear(); setReference(e.target.value); }} />
        <button type="submit" className="report-secondary" disabled={busy || result?.loading}>פתיחת הדיווח</button>
      </div>
    </form>
    <ReportDetails result={result} categories={categories} reopened onBusy={onBusy} />
  </details>;
}
