import { useState, useEffect } from "react";
import { GoogleLogin } from "@react-oauth/google";
import { ArrowLeft, Loader2 } from "lucide-react";
import BrandMark from "./BrandMark";
import { BACKEND_URL, buildAuthSession } from "../utils/authHelpers";

export default function AuthPage({
  mode = "login", // "login" | "signup"
  onSwitchMode,
  onBack,
  onAuthenticate,
}) {
  const isSignup = mode === "signup";
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [isVerifying, setIsVerifying] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [authError, setAuthError] = useState("");

  const hasGoogleClientId = Boolean(import.meta.env.VITE_GOOGLE_CLIENT_ID);

  useEffect(() => {
    const handleKeyDown = (e) => {
      if (e.key === "Escape" && onBack) {
        onBack();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [onBack]);

  // Reset inline form messages and password when switching between login and signup
  const handleModeChange = (nextMode) => {
    setAuthError("");
    setPassword("");
    if (onSwitchMode) onSwitchMode(nextMode);
  };

  const handleGoogleSuccess = async (credentialResponse) => {
    const credential = credentialResponse?.credential;
    if (!credential) {
      setAuthError("Google Sign-In did not return a credential token.");
      return;
    }

    setAuthError("");
    setIsVerifying(true);

    try {
      const res = await fetch(`${BACKEND_URL}/api/auth/google`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ credential }),
      });

      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data?.access_token || !data?.user) {
        throw new Error(data?.detail || `Authentication failed (${res.status})`);
      }

      onAuthenticate(
        buildAuthSession({
          token: data.access_token,
          user: data.user,
        })
      );
    } catch (err) {
      setAuthError(err.message || "Unable to verify Google Sign-In with backend.");
    } finally {
      setIsVerifying(false);
    }
  };

  const handleGoogleError = () => {
    setAuthError("Google Sign-In was cancelled or failed. Please try again.");
  };

  const handleEmailSubmit = async (e) => {
    e.preventDefault();
    if (isSubmitting || isVerifying) return;
    setAuthError("");

    const trimmedFirst = firstName.trim();
    const trimmedLast = lastName.trim();
    const trimmedEmail = email.trim();

    if (isSignup && (!trimmedFirst || !trimmedLast)) {
      setAuthError("Enter your first and last name to continue.");
      return;
    }

    if (!trimmedEmail || !trimmedEmail.includes("@")) {
      setAuthError("Enter a valid email address.");
      return;
    }

    if (isSignup && password.length < 6) {
      setAuthError("Password must be at least 6 characters.");
      return;
    }

    if (!isSignup && !password) {
      setAuthError("Enter your password.");
      return;
    }

    setIsSubmitting(true);
    try {
      const endpoint = isSignup ? "/api/auth/signup" : "/api/auth/login";
      const payload = isSignup
        ? {
            first_name: trimmedFirst,
            last_name: trimmedLast,
            email: trimmedEmail,
            password,
          }
        : {
            email: trimmedEmail,
            password,
          };

      const res = await fetch(`${BACKEND_URL}${endpoint}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data?.access_token || !data?.user) {
        throw new Error(data?.detail || `Authentication failed (${res.status})`);
      }

      onAuthenticate(
        buildAuthSession({
          token: data.access_token,
          user: data.user,
        })
      );
    } catch (err) {
      setAuthError(err.message || "Unable to complete authentication.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const focusRing =
    "focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-white/40";
  const inputClass =
    "w-full rounded-md border border-white/[0.12] bg-[#141518] px-3 py-2.5 text-sm text-[#F7F8F8] placeholder-[#62666D] outline-none transition-colors duration-150 focus:border-white/40";

  return (
    <div className="min-h-screen w-full bg-[#08090A] text-[#F7F8F8] flex flex-col justify-between">
      {/* Top Bar: CodePilot AI Logo + Back */}
      <header className="px-5 py-4 sm:px-8">
        <div className="flex items-center justify-between">
          <button
            type="button"
            onClick={onBack}
            className={`inline-flex items-center gap-2.5 rounded-md px-1.5 py-1 text-left hover:bg-white/[0.04] transition-colors duration-150 cursor-pointer ${focusRing}`}
          >
            <BrandMark />
            <span className="font-display text-sm font-semibold tracking-[-0.02em] text-[#F7F8F8]">
              CodePilot AI
            </span>
          </button>

          <button
            type="button"
            onClick={onBack}
            className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs text-[#8A8F98] hover:text-[#F7F8F8] hover:bg-white/[0.04] transition-colors duration-150 cursor-pointer ${focusRing}`}
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>Back</span>
          </button>
        </div>
      </header>

      {/* Centered Linear Auth Column */}
      <main className="flex-1 flex items-center justify-center px-4 py-8">
        <div className="w-full max-w-[360px] space-y-6">
          <div className="text-center space-y-1.5">
            <h1 className="font-display text-2xl font-medium tracking-[-0.025em] text-[#F7F8F8]">
              Welcome to CodePilot AI
            </h1>
            <p className="text-sm text-[#8A8F98]">
              The new way to build software
            </p>
          </div>

          {/* Google Sign-In Option */}
          <div className="rounded-md border border-white/[0.08] bg-[#0F1012] p-2 flex flex-col items-center justify-center gap-2 transition-colors duration-200">
            {hasGoogleClientId ? (
              <div
                className={`w-full flex justify-center ${
                  isVerifying || isSubmitting ? "pointer-events-none opacity-60" : ""
                }`}
              >
                <GoogleLogin
                  onSuccess={handleGoogleSuccess}
                  onError={handleGoogleError}
                  theme="filled_black"
                  shape="rectangular"
                  size="large"
                  width="340"
                  text={isSignup ? "signup_with" : "continue_with"}
                />
              </div>
            ) : (
              <div className="w-full rounded border border-amber-500/20 bg-amber-500/[0.06] px-3 py-2 font-mono text-xs text-amber-300/90 text-center">
                Set VITE_GOOGLE_CLIENT_ID in frontend/.env to enable Google Sign-In.
              </div>
            )}

            {isVerifying && (
              <div className="inline-flex items-center gap-2 text-xs font-mono text-[#8A8F98]">
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                <span>Verifying Google session...</span>
              </div>
            )}
          </div>

          {/* Subtle Divider */}
          <div className="relative flex items-center">
            <div className="flex-grow border-t border-white/[0.08]" />
            <span className="mx-3 font-mono text-[11px] text-[#62666D]">or</span>
            <div className="flex-grow border-t border-white/[0.08]" />
          </div>

          {/* Email + Password Form */}
          <form onSubmit={handleEmailSubmit} className="space-y-3.5" noValidate>
            {isSignup && (
              <div className="grid grid-cols-2 gap-2.5">
                <div>
                  <label
                    htmlFor="auth-first-name"
                    className="block text-xs font-medium text-[#D0D6E0] mb-1.5"
                  >
                    First name
                  </label>
                  <input
                    id="auth-first-name"
                    type="text"
                    autoComplete="given-name"
                    value={firstName}
                    onChange={(e) => {
                      setFirstName(e.target.value);
                      if (authError) setAuthError("");
                    }}
                    placeholder="Your first name"
                    className={inputClass}
                  />
                </div>
                <div>
                  <label
                    htmlFor="auth-last-name"
                    className="block text-xs font-medium text-[#D0D6E0] mb-1.5"
                  >
                    Last name
                  </label>
                  <input
                    id="auth-last-name"
                    type="text"
                    autoComplete="family-name"
                    value={lastName}
                    onChange={(e) => {
                      setLastName(e.target.value);
                      if (authError) setAuthError("");
                    }}
                    placeholder="Your last name"
                    className={inputClass}
                  />
                </div>
              </div>
            )}

            <div>
              <label
                htmlFor="auth-email"
                className="block text-xs font-medium text-[#D0D6E0] mb-1.5"
              >
                Email
              </label>
              <input
                id="auth-email"
                type="email"
                autoComplete="email"
                value={email}
                onChange={(e) => {
                  setEmail(e.target.value);
                  if (authError) setAuthError("");
                }}
                placeholder="Your email address"
                className={inputClass}
              />
            </div>

            <div>
              <label
                htmlFor="auth-password"
                className="block text-xs font-medium text-[#D0D6E0] mb-1.5"
              >
                Password
              </label>
              <input
                id="auth-password"
                type="password"
                autoComplete={isSignup ? "new-password" : "current-password"}
                minLength={isSignup ? 6 : undefined}
                value={password}
                onChange={(e) => {
                  setPassword(e.target.value);
                  if (authError) setAuthError("");
                }}
                placeholder={isSignup ? "Create a password (min 6 chars)" : "Your password"}
                className={inputClass}
              />
            </div>

            {authError && (
              <div
                role="alert"
                className="rounded-md bg-rose-500/10 border border-rose-500/25 px-3 py-2 text-xs text-rose-300"
              >
                {authError}
              </div>
            )}

            <button
              type="submit"
              disabled={isSubmitting || isVerifying}
              className={`w-full inline-flex items-center justify-center gap-2 rounded-md border border-white/[0.12] bg-[#16181D] hover:bg-[#1E2027] disabled:opacity-60 disabled:cursor-not-allowed py-2.5 text-sm font-medium text-[#F7F8F8] transition-colors duration-150 cursor-pointer ${focusRing}`}
            >
              {isSubmitting ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  <span>{isSignup ? "Creating account..." : "Signing in..."}</span>
                </>
              ) : (
                <span>{isSignup ? "Continue" : "Continue with email"}</span>
              )}
            </button>
          </form>

          {/* Toggle Login <-> Signup */}
          <div className="text-center text-xs text-[#8A8F98]">
            {isSignup ? (
              <>
                <span>Already have an account? </span>
                <button
                  type="button"
                  onClick={() => handleModeChange("login")}
                  className={`text-[#F7F8F8] hover:underline underline-offset-4 cursor-pointer rounded px-0.5 ${focusRing}`}
                >
                  Sign in
                </button>
              </>
            ) : (
              <>
                <span>Don&apos;t have an account? </span>
                <button
                  type="button"
                  onClick={() => handleModeChange("signup")}
                  className={`text-[#F7F8F8] hover:underline underline-offset-4 cursor-pointer rounded px-0.5 ${focusRing}`}
                >
                  Sign up
                </button>
              </>
            )}
          </div>
        </div>
      </main>

      {/* Bottom Legal Footer */}
      <footer className="px-4 py-6 text-center text-xs text-[#62666D]">
        {isSignup
          ? "By creating an account, you agree to the Terms of Service and Privacy Policy"
          : "Terms of Service and Privacy Policy"}
      </footer>
    </div>
  );
}
