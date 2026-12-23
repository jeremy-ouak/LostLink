import React from "react";
import { MailCheck, UserRound } from "lucide-react";
import CredentialsForm, { Field } from "./CredentialsForm.jsx";
import { register } from "./registrationApi.js";

export default function RegistrationForm({ initial, onPending }) {
  const reminder = <p className="signup-foot"><MailCheck size={17} aria-hidden="true" />
    נשלח אליכם קישור לאישור בדוא״ל.
  </p>;
  return <CredentialsForm initial={initial} send={register} footer={reminder}
    title="יצירת חשבון" lead="הירשמו כדי לדווח על אבדה או מציאה."
    onSuccess={(_, values) => onPending(values)}>
    {({ sending, errors }) =>
      <Field name="display_name" label="שם לתצוגה" optional icon={UserRound}
        placeholder="לדוגמה, נועה" autoComplete="nickname" dir="auto"
        defaultValue={initial?.display_name} readOnly={sending} error={errors.display_name} />}
  </CredentialsForm>;
}
