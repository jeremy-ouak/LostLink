// The cookie belongs to FastAPI. No token or password is stored in the browser by this module.
const options = { credentials: "same-origin", cache: "no-store", redirect: "error" };
const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
const emptyId = "00000000-0000-0000-0000-000000000000";

function verifiedId(data) {
  const id = data?.user?.id;
  if (data?.authenticated !== true || typeof id !== "string" || !uuid.test(id) || id === emptyId) {
    return null;
  }
  // B1/B2 expose only an authentication flag and a public identifier.
  if (Object.keys(data).length !== 2 || Object.keys(data.user).length !== 1) return null;
  return id;
}

export function credentials(values) {
  const email = typeof values.email === "string" ? values.email.trim() : "";
  const password = values.password;
  const errors = {};
  if (!email) errors.email = "יש להזין כתובת דוא״ל.";
  else if (!/^[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+$/u.test(email)) {
    errors.email = "יש להזין כתובת דוא״ל תקינה.";
  }
  // Sign-in must accept existing passwords, including leading/trailing spaces.
  if (typeof password !== "string" || !password) errors.password = "יש להזין סיסמה.";
  return { email, password, errors };
}

export function postAuth(path, body, signal) {
  return fetch(path, {
    ...options, method: "POST", signal,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

const loginMessages = {
  401: "לא ניתן להתחבר עם הפרטים שהוזנו.",
  403: "לא ניתן לשלוח בקשה מהכתובת הזו. חזרו לאתר ונסו שוב.",
  429: "בוצעו יותר מדי ניסיונות. המתינו מעט ונסו שוב.",
  503: "שירות הכניסה אינו זמין כרגע. נסו שוב בעוד כמה דקות.",
};
const unavailable = "לא ניתן להשלים את הכניסה כרגע. בדקו את החיבור ונסו שוב.";

export async function login(values, signal) {
  const { email, password, errors } = credentials(values);
  if (Object.keys(errors).length) return { errors };
  try {
    const response = await postAuth("/api/auth/login", { email, password }, signal);
    if (response.status === 200) {
      const id = verifiedId(await response.json());
      // This ID is only for comparison with the following GET. It never grants access.
      if (id) return { expectedId: id };
    } else if (response.status === 422) {
      const data = await response.json();
      if (data?.code === "invalid_fields") {
        // Only display local text, never provider diagnostics or submitted values.
        if (data.fields?.email) errors.email = "יש להזין כתובת דוא״ל תקינה.";
        if (data.fields?.password) errors.password = "יש להזין סיסמה.";
        if (Object.keys(errors).length) return { errors };
      }
    } else if (loginMessages[response.status]) {
      return { message: loginMessages[response.status], denied: response.status === 401 };
    }
  } catch {
    // Never replay credentials after an ambiguous result.
  }
  return { message: unavailable };
}

export async function verifySession(signal, expectedId = null) {
  try {
    const response = await fetch("/api/auth/session", { ...options, signal });
    if (response.status === 401) return { state: "guest" };
    if (response.status !== 200) return { state: "unavailable" };
    const id = verifiedId(await response.json());
    if (id && expectedId !== null && expectedId !== id) return { state: "guest" };
    if (id) return { state: "member", id };
  } catch {
    // An interrupted or malformed response cannot grant access to S02.
  }
  return { state: "unavailable" };
}
