import React, { useCallback, useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";
import useLogout from "./useLogout.js";
import { ArrowLeft, CircleAlert, LoaderCircle, MailOpen, RefreshCw } from "lucide-react";
import logo from "./link.svg";
import illustration from "./journey.svg";
import smallMap from "./map.svg";
import RegistrationForm from "./RegistrationForm.jsx";
import LoginForm from "./LoginForm.jsx";
import { verifySession } from "./authApi.js";
import "./registration.css";

function AccountLayout({ children, leaving = false }) {
  return <div className="account-page">
    <header>
      <div className="wrap topbar">
        <div className="identity">
          <div className="brand" dir="ltr">
            <img src={logo} alt="" /> <span>Lost<b>Link</b></span>
          </div>
          <span className="tagline">אבדות ומציאות</span>
        </div>
        {!leaving && <a className="account-link" href="/demo">
          לצפייה בהדגמה <ArrowLeft size={17} aria-hidden="true" />
        </a>}
      </div>
    </header>
    <main className="account-stage" data-screen="S01">
      <div className="account-card">
        <div className="account-content">{children}</div>
        <div className="account-art" aria-hidden="true">
          <p>לכל חפץ יש<br /><span>דרך הביתה</span></p>
          <picture>
            <source media="(max-width: 760px)" srcSet={smallMap} />
            <img src={illustration} alt="" />
          </picture>
        </div>
      </div>
    </main>
  </div>;
}

function Confirmation({ checking, retry, edit, notice }) {
  const title = useRef(null);
  useEffect(() => { title.current.focus(); }, []);
  return <div className="signup-feedback">
    <span className="signup-symbol"><MailOpen size={32} aria-hidden="true" /></span>
    <h1 ref={title} tabIndex={-1}>בדקו את הדוא״ל</h1>
    <p>להשלמת הרשמה חדשה, פתחו את קישור האישור באותו מכשיר ובאותו דפדפן שבו נרשמתם.</p>
    <p>לא מצאתם את ההודעה? בדקו גם בתיקיית הספאם. אם כבר יש לכם חשבון, <a className="login-link" href="/login">עברו לכניסה</a>.</p>
    {notice && <p className="signup-error" role="status">{notice}</p>}
    <button className="signup-submit" disabled={checking} onClick={retry}>
      {checking ? "בודקים את האישור…" : "כבר אישרתי, בדקו שוב"}
      <RefreshCw size={18} className={checking ? "turn" : ""} aria-hidden="true" />
    </button>
    <button className="signup-edit" disabled={checking} onClick={edit}>תיקון כתובת הדוא״ל</button>
  </div>;
}

// A3 redirects to "/" after its callback. Only GET /session may open S02.
function SessionGate({ children }) {
  const [session, setSession] = useState("loading");
  const [signingIn, setSigningIn] = useState(() => ["/login", "/login/"].includes(window.location.pathname));
  const expectedId = useRef(null);
  const [checking, setChecking] = useState(false);
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState("");
  const [initial, setInitial] = useState(null);
  const request = useRef(null);

  const check = useCallback(async (manual = false) => {
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setChecking(true);
    const timer = setTimeout(() => controller.abort(), 12000);
    const expected = expectedId.current;
    const { state: next, id } = await verifySession(controller.signal, expected);
    clearTimeout(timer);
    // A late response from another check must not change the current screen.
    if (request.current !== controller) return;
    request.current = null;
    setSession(next);
    setChecking(false);
    if (next === "member") {
      expectedId.current = id;
      setInitial(null);
      setPending(false);
      setNotice("");
      if (["/login", "/login/"].includes(window.location.pathname)) window.history.replaceState(null, "", "/");
    } else if (next === "guest") {
      if (expected) {
        expectedId.current = null;
        setSigningIn(true);
        setNotice("לא ניתן לאמת את החיבור. נסו להיכנס שוב.");
        window.history.replaceState(null, "", "/login");
      } else {
        setNotice(manual ? "עדיין אין חיבור פעיל. פתחו את הקישור בדוא״ל ונסו שוב." : "");
      }
    }
    // A temporary failure keeps the expected identity for a cookie-only retry.
  }, []);

  useEffect(() => {
    check();
    const restored = e => {
      if (e.persisted) {
        setSession("loading");
        check();
      }
    };
    const freeze = event => {
      // Never restore a snapshot of private data before the next server check.
      if (event.persisted) {
        request.current?.abort();
        request.current = null;
        flushSync(() => setSession("loading"));
      }
    };
    window.addEventListener("pagehide", freeze);
    window.addEventListener("pageshow", restored);
    return () => {
      window.removeEventListener("pagehide", freeze);
      window.removeEventListener("pageshow", restored);
      request.current?.abort();
      request.current = null;
    };
  }, [check]);

  useEffect(() => {
    // A confirmation link commonly opens a second tab.
    if (!pending && session !== "member") return;
    const resume = () => { if (!document.hidden) check(); };
    document.addEventListener("visibilitychange", resume);
    const timer = session === "member" ? setInterval(resume, 60000) : undefined;
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", resume);
    };
  }, [check, pending, session]);

  useEffect(() => {
    const title = session === "member" ? "האזור האישי" : pending ? "אישור הרשמה"
      : signingIn ? "כניסה לחשבון" : "יצירת חשבון";
    document.title = title + " | LostLink";
  }, [pending, session, signingIn]);

  if (session === "member") return children;

  function content() {
    if (session === "loading") return <p className="signup-progress" role="status">
      <LoaderCircle className="turn" size={23} aria-hidden="true" /> בודקים את החיבור…
    </p>;
    if (session === "unavailable") return <div className="signup-feedback" role="alert">
      <span className="signup-symbol"><CircleAlert size={32} aria-hidden="true" /></span>
      <h1>לא ניתן לבדוק את החיבור</h1>
      <p>בדקו את החיבור לאינטרנט ונסו שוב בעוד רגע.</p>
      <button className="signup-submit" disabled={checking} onClick={() => check()}>
        {checking ? "בודקים…" : "ניסיון חוזר"} <RefreshCw size={18} aria-hidden="true" />
      </button>
    </div>;
    if (pending) return <Confirmation checking={checking} notice={notice} retry={() => check(true)}
      edit={() => { setPending(false); setNotice(""); }} />;
    if (signingIn) return <LoginForm initial={initial} notice={notice} onVerify={(id, email) => {
      expectedId.current = id;
      setInitial({ email });
      setSession("loading");
      check();
    }} />;
    return <RegistrationForm initial={initial} onPending={values => {
      setInitial(values);
      setPending(true);
    }} />;
  }
  return <AccountLayout>{content()}</AccountLayout>;
}

// Outermost gate: signing out removes the home, its state and pending checks at once.
export default function AccountGate({ children }) {
  const { phase, signOut } = useLogout();

  useEffect(() => {
    if (phase !== "ready") document.title = "יציאה מהחשבון | LostLink";
  }, [phase]);

  if (phase === "ready") return <SessionGate>{children(signOut)}</SessionGate>;
  return <AccountLayout leaving>
    {phase === "leaving" ? <p className="signup-progress" role="status">
      <LoaderCircle className="turn" size={23} aria-hidden="true" /> יוצאים מהחשבון…
    </p> : <div className="signup-feedback" role="alert">
      <span className="signup-symbol"><CircleAlert size={32} aria-hidden="true" /></span>
      <h1>היציאה טרם אושרה</h1>
      <p>המידע האישי מוסתר. בדקו את החיבור לאינטרנט ונסו שוב כדי להשלים את היציאה.</p>
      <button type="button" className="signup-submit" onClick={signOut}>
        ניסיון חוזר <RefreshCw size={18} aria-hidden="true" />
      </button>
    </div>}
  </AccountLayout>;
}
