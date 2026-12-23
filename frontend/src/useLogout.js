import { useCallback, useEffect, useRef, useState } from "react";
import { logout, logoutKey, pendingLogout, rememberLogout } from "./logoutApi.js";

// Keep the private tree unmounted until logout is confirmed, including while retrying.
export default function useLogout() {
  const [phase, setPhase] = useState(() => pendingLogout() ? "retry" : "ready");
  const request = useRef(null);

  const returnToLogin = useCallback(() => {
    request.current?.abort();
    request.current = null;
    setPhase("leaving");
    window.location.replace("/login");
  }, []);

  useEffect(() => {
    function changed(event) {
      if (event.key !== logoutKey) return;
      if (event.newValue === null) returnToLogin();
      else if (!request.current) setPhase("retry");
    }
    function restored(event) {
      if (event.persisted && pendingLogout()) setPhase("retry");
    }
    window.addEventListener("storage", changed);
    window.addEventListener("pageshow", restored);
    return () => {
      window.removeEventListener("storage", changed);
      window.removeEventListener("pageshow", restored);
      request.current?.abort();
      request.current = null;
    };
  }, [returnToLogin]);

  async function signOut() {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setPhase("leaving");
    rememberLogout(true);
    const timer = setTimeout(() => controller.abort(), 10000);
    const confirmed = await logout(controller.signal);
    clearTimeout(timer);
    if (request.current !== controller) return;
    request.current = null;
    if (confirmed) {
      rememberLogout(false);
      returnToLogin();
    } else {
      setPhase("retry");
    }
  }

  return { phase, signOut };
}
