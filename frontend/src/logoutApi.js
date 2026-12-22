// State for the UI only. The server remains the authority for every private read.
export const logoutKey = "lostlink.logoutPending";

export function pendingLogout() {
  try {
    return window.localStorage.getItem(logoutKey) === "1";
  } catch {
    return false;
  }
}

export function rememberLogout(pending) {
  try {
    // Non-secret flag shared by tabs so F5 cannot reopen S02 during an uncertain logout.
    if (pending) window.localStorage.setItem(logoutKey, "1");
    else window.localStorage.removeItem(logoutKey);
  } catch {
    // Storage can be blocked. Continue using the current tab's in-memory guard.
  }
}

export async function logout(signal) {
  try {
    const response = await fetch("/api/auth/logout", {
      method: "POST", credentials: "same-origin", cache: "no-store",
      redirect: "error", signal,
    });
    return response.status === 204;
  } catch {
    return false;
  }
}
