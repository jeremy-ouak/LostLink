import React, { useEffect, useRef, useState } from "react";
import { ArrowLeft, CircleAlert, Eye, EyeOff, LoaderCircle, LockKeyhole, Mail, MailCheck, UserRound } from "lucide-react";
import { register } from "./registrationApi.js";

function Field({ name, label, optional, hint, icon: Icon, error, children, ...input }) {
  const description = error || hint;
  return (
    <div className="signup-field">
      <label htmlFor={name}>{label}{optional && <span> (לא חובה)</span>}</label>
      <div className="signup-control" data-invalid={Boolean(error)}>
        <Icon aria-hidden="true" size={19} />
        <input {...input} name={name} id={name} required={!optional}
          aria-invalid={Boolean(error)}
          aria-describedby={description ? name + "-note" : undefined} />
        {children}
      </div>
      {description && <p id={name + "-note"} className={error ? "field-error" : "field-hint"}
        role={error ? "alert" : undefined}>{description}</p>}
    </div>
  );
}

export default function RegistrationForm({ initial, onPending }) {
  const [visible, setVisible] = useState(false);
  const [sending, setSending] = useState(false);
  const [errors, setErrors] = useState({});
  const [message, setMessage] = useState("");
  const request = useRef(null);

  useEffect(() => () => request.current?.abort(), []);

  function edit(event) {
    const name = event.target.name;
    if (errors[name]) setErrors(current => ({ ...current, [name]: undefined }));
    if (message) setMessage("");
  }

  async function submit(event) {
    event.preventDefault();
    if (request.current) return;
    const form = event.currentTarget;
    const values = Object.fromEntries(new FormData(form));
    const controller = new AbortController();
    request.current = controller;
    setSending(true);
    setErrors({});
    setMessage("");
    const timer = setTimeout(() => controller.abort(), 13000);
    const result = await register(values, controller.signal);
    clearTimeout(timer);
    request.current = null;
    if (!form.isConnected) return;
    setSending(false);
    if (result.pending) {
      // Only non-secret defaults may return if the user corrects the address.
      form.reset();
      onPending({ email: values.email.trim(), display_name: values.display_name });
      return;
    }
    if (result.errors) {
      setErrors(result.errors);
      const first = Array.from(form.elements).find(field => result.errors[field.name]);
      requestAnimationFrame(() => first?.focus());
    } else {
      setMessage(result.message);
    }
  }

  return (
    <form className="signup-form" aria-labelledby="signup-title" noValidate
      method="post" onSubmit={submit} onChange={edit} aria-busy={sending}>
      <h1 id="signup-title">יצירת חשבון</h1>
      <p className="signup-lead">הירשמו כדי לדווח על אבדה או מציאה.</p>
      <Field name="display_name" label="שם לתצוגה" optional icon={UserRound}
        placeholder="לדוגמה, נועה" autoComplete="nickname" dir="auto"
        defaultValue={initial?.display_name} readOnly={sending} error={errors.display_name} />
      <Field name="email" label="כתובת דוא״ל" icon={Mail} type="email" dir="ltr"
        autoComplete="email" autoCapitalize="none" spellCheck={false} placeholder="name@example.com"
        defaultValue={initial?.email} readOnly={sending} error={errors.email} />
      <Field name="password" label="סיסמה" icon={LockKeyhole} dir="ltr"
        type={visible ? "text" : "password"} hint="לפחות 8 תווים" minLength={8}
        autoComplete="new-password" autoCapitalize="none" spellCheck={false}
        readOnly={sending} error={errors.password}>
        <button type="button" className="reveal" disabled={sending}
          aria-label={visible ? "הסתרת הסיסמה" : "הצגת הסיסמה"}
          onClick={() => setVisible(value => !value)}>
          {visible ? <EyeOff size={20} aria-hidden="true" /> : <Eye size={20} aria-hidden="true" />}
        </button>
      </Field>
      {message && <p className="signup-error" role="alert">
        <CircleAlert size={18} aria-hidden="true" />{message}
      </p>}
      <button className="signup-submit" type="submit" disabled={sending}>
        {sending ? <>שולחים בקשה…<LoaderCircle className="turn" size={20} aria-hidden="true" /></>
          : <>הרשמה<ArrowLeft size={20} aria-hidden="true" /></>}
      </button>
      <p className="signup-foot"><MailCheck size={17} aria-hidden="true" />
        נשלח אליכם קישור לאישור בדוא״ל.
      </p>
    </form>
  );
}
