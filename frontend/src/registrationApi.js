// Keep the browser on the LostLink origin. FastAPI owns the Supabase exchange.
const messages = {
  403: "לא ניתן לשלוח בקשה מהכתובת הזו. חזרו לאתר ונסו שוב.",
  429: "נשלחו יותר מדי בקשות. המתינו מעט ונסו שוב.",
  503: "שירות ההרשמה אינו זמין כרגע. נסו שוב בעוד כמה דקות.",
};
const unavailable = "לא ניתן להשלים את ההרשמה כרגע. בדקו את החיבור ונסו שוב.";
const options = { credentials: "same-origin", cache: "no-store", redirect: "error" };
const fields = ["email", "password", "display_name"];

export function prepareRegistration(values) {
  const email = values.email?.trim() || "";
  const password = values.password;
  const name = values.display_name?.trim();
  const errors = {};
  if (!email) errors.email = "יש להזין כתובת דוא״ל.";
  else if (!/^[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+$/u.test(email)) {
    errors.email = "יש להזין כתובת דוא״ל תקינה.";
  }
  // Count Unicode code points like the server, keeping spaces exactly as typed.
  if (typeof password !== "string" || !password) errors.password = "יש להזין סיסמה.";
  else if ([...password].length < 8) errors.password = "יש להזין לפחות 8 תווים.";
  if (Object.keys(errors).length) return { errors };
  const body = { email, password };
  if (name) body.display_name = name;
  return { body };
}

export async function register(values, signal) {
  const { body, errors } = prepareRegistration(values);
  if (errors) return { errors };
  try {
    const response = await fetch("/api/auth/register", {
      ...options, method: "POST", signal,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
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

const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
export async function readSession(signal) {
  try {
    const response = await fetch("/api/auth/session", { ...options, signal });
    if (response.status === 401) return "guest";
    if (response.status !== 200) return "unavailable";
    const data = await response.json();
    const id = data?.user?.id;
    if (data?.authenticated === true && typeof id === "string" && uuid.test(id) &&
        !/^0{8}-(?:0{4}-){3}0{12}$/.test(id)) return "member";
  } catch {
    // An interrupted or malformed response cannot grant access to S02.
  }
  return "unavailable";
}
