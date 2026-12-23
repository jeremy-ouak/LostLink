import React from "react";
import CredentialsForm from "./CredentialsForm.jsx";
import { login } from "./authApi.js";

export default function LoginForm({ initial, notice, onVerify }) {
  return <CredentialsForm signingIn initial={initial} notice={notice} send={login}
    title="ברוכים השבים" lead="היכנסו כדי לדווח על אבדה או מציאה."
    onSuccess={({ expectedId }, { email }) => onVerify(expectedId, email)} />;
}
