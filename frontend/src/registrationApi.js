import { credentials, postAuth, verifySession } from "./authApi.js";
// Keep the A4 status-only interface for existing callers.
export async function readSession(signal) {
  return (await verifySession(signal)).state;
}

const messages = {
  403: "לא ניתן לשלוח בקשה מהכתובת הזו. חזרו לאתר ונסו שוב.",
  429: "נשלחו יותר מדי בקשות. המתינו מעט ונסו שוב.",
  503: "שירות ההרשמה אינו זמין כרגע. נסו שוב בעוד כמה דקות.",
};
const unavailable = "לא ניתן להשלים את ההרשמה כרגע. בדקו את החיבור ונסו שוב.";
const fields = ["email", "password", "display_name"];

export function prepareRegistration(values) {
  const { email, password, errors } = credentials(values);
  const name = values.display_name?.trim();
  // The eight-character policy only applies to new accounts.
  if (!errors.password && [...password].length < 8) errors.password = "יש להזין לפחות 8 תווים.";
  if (Object.keys(errors).length) return { errors };
  const body = { email, password };
  if (name) body.display_name = name;
  return { body };
}

export async function register(values, signal) {
  const { body, errors } = prepareRegistration(values);
  if (errors) return { errors };
  try {
    const response = await postAuth("/api/auth/register", body, signal);
    if (response.status !== 202 && response.status !== 422) {
      return { message: messages[response.status] || unavailable };
    }
    const data = await response.json();
    if (response.status === 202 && data?.status === "check_email_or_sign_in" &&
        data.authenticated === false) {
      return { pending: true };
    }
    if (response.status === 422 && data?.code === "invalid_fields") {
      const errors = {};
      for (const field of fields) {
        const text = data.fields?.[field];
        if (typeof text === "string" && text.trim()) errors[field] = text;
      }
      if (Object.keys(errors).length) return { errors };
    }
  } catch {
    // Do not render network exceptions, HTML, or raw FastAPI validation details.
  }
  return { message: unavailable };
}
