import React, { useEffect, useRef, useState } from "react";
import { ArrowLeft, CircleAlert, Eye, EyeOff, LoaderCircle, LockKeyhole, Mail } from "lucide-react";

export function Field({ name, label, optional, hint, icon: Icon, error, children, ...input }) {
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

// Shared by both modes of S01. Keep the password in the form, never in the parent.
export default function CredentialsForm({
  signingIn = false, initial, notice = "", send, onSuccess, title, lead, children, footer,
}) {
  const [visible, setVisible] = useState(false);
  const [sending, setSending] = useState(false);
  const [errors, setErrors] = useState({});
  const [message, setMessage] = useState(notice);
  const request = useRef(null);

  useEffect(() => () => {
    request.current?.abort();
    request.current = null;
  }, []);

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
    if (signingIn) setVisible(false);
    setErrors({});
    setMessage("");
    const timer = setTimeout(() => controller.abort(), 13000);
    const result = await send(values, controller.signal);
    clearTimeout(timer);
    if (request.current !== controller) return;
    request.current = null;
    if (!form.isConnected) return;
    setSending(false);
    if (signingIn ? result.expectedId : result.pending) {
      form.reset();
      onSuccess(result, { email: values.email.trim(), display_name: values.display_name });
      return;
    }
    if (result.errors) {
      setErrors(result.errors);
      const first = Array.from(form.elements).find(field => result.errors[field.name]);
      requestAnimationFrame(() => first?.focus());
    } else {
      setMessage(result.message);
      if (result.denied) {
        form.elements.password.value = "";
        form.elements.password.focus();
      }
    }
  }

  return (
    <form className="signup-form" aria-labelledby="account-title" noValidate
      method="post" onSubmit={submit} onChange={edit} aria-busy={sending}>
      <nav className="account-modes" aria-label="גישה לחשבון">
        <a href={sending ? undefined : "/login"} aria-disabled={sending}
          aria-current={signingIn ? "page" : undefined}
          onClick={e => { if (signingIn) e.preventDefault(); }}>כניסה</a>
        <a href={sending ? undefined : "/"} aria-disabled={sending}
          aria-current={!signingIn ? "page" : undefined}
          onClick={e => { if (!signingIn) e.preventDefault(); }}>הרשמה</a>
      </nav>
      <h1 id="account-title">{title}</h1>
      <p className="signup-lead">{lead}</p>
      {children?.({ sending, errors })}
      <Field name="email" label="כתובת דוא״ל" icon={Mail} type="email" dir="ltr"
        autoComplete={signingIn ? "username" : "email"} autoCapitalize="none"
        spellCheck={false} placeholder="name@example.com"
        defaultValue={initial?.email} readOnly={sending} error={errors.email} />
      <Field name="password" label="סיסמה" icon={LockKeyhole} dir="ltr"
        type={visible ? "text" : "password"} hint={signingIn ? undefined : "לפחות 8 תווים"}
        minLength={signingIn ? undefined : 8}
        autoComplete={signingIn ? "current-password" : "new-password"} autoCapitalize="none" spellCheck={false}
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
        {sending ? <>{signingIn ? "מתחברים…" : "שולחים בקשה…"}
          <LoaderCircle className="turn" size={20} aria-hidden="true" /></>
          : <>{signingIn ? "כניסה לחשבון" : "הרשמה"}<ArrowLeft size={20} aria-hidden="true" /></>}
      </button>
      {footer}
    </form>
  );
}
