import { googleLogout } from "@react-oauth/google";

export const AUTH_STORAGE_KEY = "codepilot_auth_session_v1";
export const BACKEND_URL = import.meta.env.VITE_BACKEND_URL || "http://localhost:8000";
export const UNAUTHORIZED_EVENT = "codepilot:unauthorized";

export function deriveInitials(emailOrName) {
  const clean = (emailOrName || "Developer").split("@")[0].trim();
  const parts = clean.split(/[._\-\s]+/).filter(Boolean);
  if (parts.length >= 2) {
    return (parts[0][0] + parts[1][0]).toUpperCase();
  }
  return clean.slice(0, 2).toUpperCase() || "CP";
}

export function isJwtExpired(token) {
  if (!token || typeof token !== "string") return true;
  const parts = token.split(".");
  if (parts.length !== 3) return true;
  try {
    const base64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    const padded = base64 + "=".repeat((4 - (base64.length % 4)) % 4);
    const payload = JSON.parse(atob(padded));
    if (typeof payload.exp !== "number") return true;
    return payload.exp * 1000 <= Date.now();
  } catch {
    return true;
  }
}

export function buildAuthSession({ token, user }) {
  return {
    token,
    sub: user?.sub || "",
    email: user?.email || "",
    name: user?.name || user?.email || "Authenticated User",
    picture: user?.picture || "",
    auth_provider: user?.auth_provider || (user?.picture ? "google" : "local"),
    initials: deriveInitials(user?.name || user?.email),
    signedInAt: new Date().toISOString(),
  };
}

export const buildGoogleAuthSession = buildAuthSession;

export function getStoredSession() {
  try {
    const raw = localStorage.getItem(AUTH_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (!parsed || !parsed.token || !parsed.email || isJwtExpired(parsed.token)) {
      localStorage.removeItem(AUTH_STORAGE_KEY);
      return null;
    }
    return parsed;
  } catch {
    try {
      localStorage.removeItem(AUTH_STORAGE_KEY);
    } catch {
      // Ignore storage cleanup errors
    }
    return null;
  }
}

export function saveAuthSession(session) {
  try {
    localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify(session));
  } catch (e) {
    console.warn("Failed to persist session to localStorage", e);
  }
}

export function clearAuthSession() {
  try {
    localStorage.removeItem(AUTH_STORAGE_KEY);
  } catch (e) {
    console.warn("Failed to clear session from localStorage", e);
  }
  try {
    googleLogout();
  } catch {
    // Ignore if Google Identity Services script is unavailable
  }
}

export function triggerUnauthorizedLogout() {
  clearAuthSession();
  window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
}

export async function authFetch(urlOrPath, options = {}) {
  const session = getStoredSession();
  if (!session?.token) {
    triggerUnauthorizedLogout();
    throw new Error("Authentication required");
  }

  const targetUrl = urlOrPath.startsWith("http")
    ? urlOrPath
    : `${BACKEND_URL}${urlOrPath}`;

  const headers = new Headers(options.headers || {});
  headers.set("Authorization", `Bearer ${session.token}`);

  const response = await fetch(targetUrl, {
    ...options,
    headers,
  });

  if (response.status === 401) {
    triggerUnauthorizedLogout();
  }

  return response;
}
