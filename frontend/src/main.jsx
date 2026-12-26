import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Backpack, Check, CircleAlert, CircleHelp, CircleUserRound, Headphones, Info, KeyRound, LogOut,
  Package, PackageCheck, RefreshCw, RotateCcw, Search, Tag, X
} from "lucide-react";
import { loadOptions, paths } from "./api.js";
import logo from "./link.svg";
import map from "./map.svg";
import "@fontsource-variable/heebo";
import "./styles.css";
import AccountGate from "./AccountGate.jsx";
import ReportForm from "./ReportForm.jsx";
import { ReportReceipt, ReportLookup } from "./ReportReader.jsx";

const icons = {
  lost: Search, found: PackageCheck, bags: Backpack,
  electronics: Headphones, keys: KeyRound,
};

// Each list can be retried independently, including when Docker is still starting.
function useOptions(path) {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState({ state: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    const timeout = setTimeout(() => controller.abort(), 16000);
    setResult({ state: "loading" });
    loadOptions(path, controller.signal)
      .then(rows => { if (active) setResult({ state: "ready", rows }); })
      .catch(() => { if (active) setResult({ state: "error" }); })
      .finally(() => clearTimeout(timeout));
    return () => {
      active = false;
      clearTimeout(timeout);
      controller.abort();
    };
  }, [path, attempt]);

  return { ...result, retry: () => setAttempt(previous => previous + 1) };
}

function Help({ personal = false }) {
  const dialog = useRef(null);
  return <>
    <button type="button" className="help" onClick={() => dialog.current.showModal()}>
      <CircleHelp size={18} aria-hidden="true" /> איך זה עובד?
    </button>
    <dialog ref={dialog} aria-labelledby="help-title">
      <button className="close" aria-label="סגירה" onClick={() => dialog.current.close()}>
        <X size={21} aria-hidden="true" />
      </button>
      <h2 id="help-title">איך זה עובד?</h2>
      <ol>
        <li>בחרו אם איבדתם חפץ או מצאתם חפץ.</li>
        <li>בחרו את הקטגוריה המתאימה לחפץ.</li>
        <li>בדקו את הבחירה בתחתית המסך. אפשר להתחיל מחדש בכל רגע.</li>
      </ol>
      <p>{personal
        ? "לאחר בחירת סוג וקטגוריה אפשר למלא טופס ולשמור דיווח בחשבון המחובר. בדיווח מציאה ניתן להוסיף סימני זיהוי חסויים."
        : "זוהי הדגמה בלבד: אפשר לבחור סוג דיווח וקטגוריה, אך לא ניתן לשלוח או לשמור דיווח."}</p>
    </dialog>
  </>;
}

function Options({ source, group, value, onChange, disabled = false }) {
  const isType = group === "types";
  const label = isType ? "סוגי הדיווח" : "הקטגוריות";
  if (source.state === "loading") {
    return <p role="status" className="loading">טוען את {label}…</p>;
  }
  if (source.state === "error") {
    return <div role="alert" className="warning">
      <CircleAlert size={20} aria-hidden="true" />
      <span>לא ניתן לטעון את {label}. בדקו את החיבור ונסו שוב.</span>
      <button onClick={source.retry}>
        <RefreshCw size={16} aria-hidden="true" /> ניסיון חוזר
      </button>
    </div>;
  }

  return (
    <div className={"choices " + group} role="group" aria-label={label}>
      {source.rows.map(row => {
        const Icon = icons[row.code] || (isType ? Package : Tag);
        const checked = row.code === value?.code;
        return (
          <button type="button" key={row.code} className="choice"
            data-code={row.code} aria-pressed={checked} disabled={disabled}
            onClick={() => onChange(row)}>
            <span className="symbol">
              <Icon size={isType ? 29 : 24} strokeWidth={1.9} aria-hidden="true" />
            </span>
            {row.label_he}
            <span className="indicator" aria-hidden="true">
              {checked && <Check size={14} strokeWidth={3} />}
            </span>
          </button>
        );
      })}
    </div>
  );
}

function Home({ personal = false, onLogout }) {
  const types = useOptions(paths.types);
  const categories = useOptions(paths.categories);
  const [type, setType] = useState(null);
  const [category, setCategory] = useState(null);

  const [sending, setSending] = useState(false);
  const [receipt, setReceipt] = useState(null);

  function chooseCategory(next) {
    if (sending || next?.code === category?.code) return;
    setReceipt(null);
    setCategory(next);
  }

  function chooseType(next) {
    if (sending) return;
    if (type?.code !== next?.code) setReceipt(null);
    if (type?.code !== next?.code) setCategory(null);
    setType(next);
  }

  return <>
    <header>
      <div className="wrap topbar">
        <div className="identity">
          <div className="brand" dir="ltr">
            <img src={logo} alt="" /> <span>Lost<b>Link</b></span>
          </div>
          <span className="tagline">אבדות ומציאות</span>
        </div>
        <div className="account-nav">
          {personal ? <span className="account-label">
            <CircleUserRound size={19} aria-hidden="true" /> האזור האישי
          </span> : <>
            <a className="account-link" href="/login">כניסה</a>
            <a className="account-link" href="/">הרשמה</a>
          </>}
          <Help personal={personal} />
          {personal && <button className="account-logout" type="button"
            aria-label="יציאה מהחשבון" title="יציאה מהחשבון" onClick={onLogout}>
            <LogOut size={18} aria-hidden="true" />
            <span>יציאה</span>
          </button>}
        </div>
      </div>
    </header>
    <main data-screen={personal ? "S02" : "demo"}>
      <div className="hero">
        <div className="wrap intro">
          <div>
            <h1>איבדתם או מצאתם חפץ?</h1>
            <p>בחרו את סוג הדיווח ואת הקטגוריה המתאימה לחפץ.</p>
          </div>
          <img className="map" src={map} alt="" />
        </div>
      </div>

      <div className="wrap panel">
        <section aria-labelledby="types-heading">
          <h2 id="types-heading"><span>1</span>סוג הדיווח</h2>
          <Options source={types} group="types" value={type} disabled={sending} onChange={chooseType} />
        </section>
        <section aria-labelledby="category-heading">
          <h2 id="category-heading"><span>2</span>קטגוריית החפץ</h2>
          <p className="hint" aria-live="polite">
            {type?.description_he || "כדי לבחור קטגוריה, בחרו תחילה סוג דיווח."}
          </p>
          <Options source={categories} group="categories" value={category}
            disabled={!type || sending} onChange={chooseCategory} />
        </section>
        {personal && type && category && (receipt
          ? <ReportReceipt saved={receipt} busy={sending} categories={categories.rows} onBusy={setSending}
              onBack={() => chooseCategory(null)} />
          : <ReportForm key={type.code} type={type} category={category} onBusy={setSending}
              onSaved={setReceipt} onBack={() => chooseCategory(null)} />)}
        <div className="result">
          <div role="status">
            {type && category && <strong>{type.label_he} · {category.label_he}</strong>}
            <div className="note">
              <Info size={17} aria-hidden="true" />
              <span>{receipt ? "שמרו את מספר הדיווח כדי לפתוח את פרטיו גם אחרי רענון הדף." : personal ? (type && category ? "השלימו את הטופס כדי לשמור את הדיווח בחשבונכם." : "הבחירה תוביל לטופס דיווח לאחר בחירת סוג וקטגוריה.")
                : "מסך הדגמה בלבד. הבחירה אינה נשמרת ולא נשלח דיווח."}</span>
            </div>
          </div>
          {type && <button className="reset" disabled={sending} onClick={() => chooseType(null)}>
            <RotateCcw size={16} aria-hidden="true" /> התחלה מחדש
          </button>}
        </div>
        {personal && !category && <ReportLookup busy={sending} onBusy={setSending} key={type?.code || "start"} categories={categories.rows ?? []} />}
      </div>
    </main>
  </>;
}

// The public demo uses only the two public lists, never account data.
createRoot(document.getElementById("root")).render(
  window.location.pathname === "/demo"
    ? <Home />
    : <AccountGate>{signOut => <Home personal onLogout={signOut} />}</AccountGate>
);
