import { useEffect, useState } from "react";
import {
  Code2,
  Cpu,
  Loader2,
  LogOut,
  RefreshCw,
  ShieldCheck,
  User,
  X,
} from "lucide-react";
import { authFetch } from "../utils/authHelpers";

const TABS = [
  { id: "model", label: "Model & Agent", icon: Cpu },
  { id: "sandbox", label: "Sandbox & HITL", icon: ShieldCheck },
  { id: "editor", label: "Editor", icon: Code2 },
  { id: "account", label: "Account", icon: User },
];

function ToggleRow({ id, label, description, checked, onChange }) {
  return (
    <div className="flex items-start justify-between gap-4 py-3.5 first:pt-0 last:pb-0">
      <div className="space-y-0.5">
        <label htmlFor={id} className="block text-xs font-medium text-[#F7F8F8] cursor-pointer">
          {label}
        </label>
        {description && (
          <p className="text-[11px] leading-relaxed text-[#62666D]">{description}</p>
        )}
      </div>
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        onClick={() => onChange(!checked)}
        className={`relative inline-flex h-5 w-9 shrink-0 items-center rounded-full border transition-colors duration-150 cursor-pointer focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-white/40 ${
          checked
            ? "border-white/30 bg-[#F7F8F8]"
            : "border-white/[0.12] bg-[#16181D]"
        }`}
      >
        <span
          className={`inline-block h-3.5 w-3.5 rounded-full transition-transform duration-150 ${
            checked
              ? "translate-x-4 bg-[#08090A]"
              : "translate-x-0.5 bg-[#8A8F98]"
          }`}
        />
      </button>
    </div>
  );
}

export default function SettingsModal({
  isOpen,
  onClose,
  settings,
  onSaveSettings,
  sandboxStatus = "checking",
  session = null,
  onSignOut = null,
  onSandboxReset = null,
}) {
  const [activeTab, setActiveTab] = useState("model");
  const [draft, setDraft] = useState(settings);
  const [availableModels, setAvailableModels] = useState([
    settings?.model || "qwen2.5-coder:1.5b",
  ]);
  const [loadingModels, setLoadingModels] = useState(false);
  const [resettingSandbox, setResettingSandbox] = useState(false);
  const [resetFeedback, setResetFeedback] = useState(null);

  useEffect(() => {
    if (!isOpen) return;
    setDraft(settings);
    setResetFeedback(null);

    let cancelled = false;
    const fetchModels = async () => {
      setLoadingModels(true);
      try {
        const res = await authFetch("/api/models");
        if (res.ok) {
          const data = await res.json();
          const list = Array.isArray(data?.models) && data.models.length > 0
            ? data.models
            : ["qwen2.5-coder:1.5b"];
          if (!cancelled) {
            setAvailableModels(
              list.includes(settings.model) ? list : [settings.model, ...list]
            );
          }
        }
      } catch {
        if (!cancelled) {
          setAvailableModels((prev) =>
            prev.length > 0 ? prev : ["qwen2.5-coder:1.5b"]
          );
        }
      } finally {
        if (!cancelled) setLoadingModels(false);
      }
    };

    fetchModels();
    return () => {
      cancelled = true;
    };
  }, [isOpen, settings]);

  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const handleResetSandbox = async () => {
    if (resettingSandbox) return;
    setResettingSandbox(true);
    setResetFeedback(null);
    try {
      const res = await authFetch("/api/sandbox/reset", { method: "POST" });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        throw new Error(data?.detail || `HTTP ${res.status}`);
      }
      setResetFeedback({
        type: "success",
        text: data?.message || "Sandbox container reset and restarted.",
      });
      if (onSandboxReset) onSandboxReset();
    } catch (err) {
      setResetFeedback({
        type: "error",
        text: err.message || "Failed to reset Docker sandbox.",
      });
    } finally {
      setResettingSandbox(false);
    }
  };

  const handleSave = () => {
    onSaveSettings(draft);
    onClose();
  };

  const providerLabel =
    session?.auth_provider === "google" || session?.picture
      ? "Google OAuth2"
      : "Email & Password";

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="IDE Settings"
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-[2px] p-4"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-2xl bg-[#0F1012] border border-white/[0.12] rounded-lg shadow-2xl overflow-hidden flex flex-col"
      >
        {/* Modal Header */}
        <div className="h-11 px-4 border-b border-white/[0.08] flex items-center justify-between shrink-0">
          <div className="flex items-center gap-2.5">
            <h2 className="font-display text-sm font-medium tracking-[-0.01em] text-[#F7F8F8]">
              Settings
            </h2>
            <kbd className="rounded border border-white/[0.08] bg-[#16181D] px-1.5 py-0.5 font-mono text-[10px] text-[#62666D]">
              ⌘,
            </kbd>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close Settings"
            className="p-1 rounded text-[#8A8F98] hover:text-[#F7F8F8] hover:bg-white/[0.06] transition-colors duration-150 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Two-Column Settings Body */}
        <div className="flex min-h-[370px] max-h-[72vh]">
          {/* Left Vertical Tab Navigation */}
          <nav
            aria-label="Settings sections"
            className="w-44 shrink-0 border-r border-white/[0.08] bg-[#08090A]/60 p-2 space-y-0.5 text-xs"
          >
            {TABS.map((tab) => {
              const Icon = tab.icon;
              const isActive = activeTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setActiveTab(tab.id)}
                  className={`w-full flex items-center gap-2 px-2.5 py-2 rounded text-left transition-colors duration-150 cursor-pointer ${
                    isActive
                      ? "bg-white/[0.08] text-[#F7F8F8] font-medium"
                      : "text-[#8A8F98] hover:text-[#D0D6E0] hover:bg-white/[0.04]"
                  }`}
                >
                  <Icon className="w-3.5 h-3.5 shrink-0" />
                  <span className="truncate">{tab.label}</span>
                </button>
              );
            })}
          </nav>

          {/* Right Content Pane */}
          <div className="flex-1 p-5 text-xs text-[#D0D6E0] overflow-y-auto">
            {activeTab === "model" && (
              <div className="divide-y divide-white/[0.08]">
                <div className="pb-4 space-y-2">
                  <div className="flex items-center justify-between">
                    <label htmlFor="settings-model-select" className="font-medium text-[#F7F8F8]">
                      Active Ollama Model
                    </label>
                    {loadingModels && (
                      <span className="inline-flex items-center gap-1 font-mono text-[11px] text-[#62666D]">
                        <Loader2 className="w-3 h-3 animate-spin" />
                        <span>Querying Ollama...</span>
                      </span>
                    )}
                  </div>
                  <p className="text-[11px] text-[#62666D]">
                    Discovered from local Ollama <span className="font-mono">/api/tags</span> with fallback to <span className="font-mono">qwen2.5-coder:1.5b</span>.
                  </p>
                  <select
                    id="settings-model-select"
                    value={draft.model}
                    onChange={(e) => setDraft((prev) => ({ ...prev, model: e.target.value }))}
                    className="w-full rounded border border-white/[0.12] bg-[#141518] px-2.5 py-2 font-mono text-xs text-[#F7F8F8] focus:outline-none focus:border-white/30"
                  >
                    {availableModels.map((m) => (
                      <option key={m} value={m}>
                        {m}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="pt-4 space-y-2.5">
                  <div className="flex items-center justify-between">
                    <label htmlFor="settings-temperature" className="font-medium text-[#F7F8F8]">
                      Sampling Temperature
                    </label>
                    <span className="font-mono text-[11px] text-[#F7F8F8] bg-white/[0.06] border border-white/[0.08] rounded px-1.5 py-0.5">
                      {Number(draft.temperature).toFixed(2)}
                    </span>
                  </div>
                  <p className="text-[11px] text-[#62666D]">
                    Lower values keep tool calls deterministic; higher values increase variation.
                  </p>
                  <input
                    id="settings-temperature"
                    type="range"
                    min="0.0"
                    max="0.8"
                    step="0.05"
                    value={draft.temperature}
                    onChange={(e) =>
                      setDraft((prev) => ({
                        ...prev,
                        temperature: parseFloat(e.target.value),
                      }))
                    }
                    className="w-full accent-[#F7F8F8] cursor-pointer"
                  />
                  <div className="flex justify-between font-mono text-[10px] text-[#62666D]">
                    <span>0.00 (Deterministic)</span>
                    <span>0.80 (Creative)</span>
                  </div>
                </div>
              </div>
            )}

            {activeTab === "sandbox" && (
              <div className="divide-y divide-white/[0.08]">
                <div className="pb-4 flex items-center justify-between gap-3">
                  <div className="space-y-1">
                    <div className="font-medium text-[#F7F8F8]">Docker Sandbox Container</div>
                    <div className="flex items-center gap-2 font-mono text-[11px]">
                      <span
                        className={`h-1.5 w-1.5 rounded-full ${
                          sandboxStatus === "connected"
                            ? "bg-emerald-400/90"
                            : sandboxStatus === "disconnected"
                            ? "bg-rose-400/90"
                            : "bg-[#62666D]"
                        }`}
                      />
                      <span className="text-[#8A8F98]">
                        {sandboxStatus === "connected"
                          ? "Connected (codepilot-runner)"
                          : sandboxStatus === "disconnected"
                          ? "Disconnected / Offline"
                          : "Checking status..."}
                      </span>
                    </div>
                  </div>

                  <button
                    type="button"
                    onClick={handleResetSandbox}
                    disabled={resettingSandbox}
                    className="inline-flex items-center gap-1.5 rounded border border-white/[0.12] bg-[#16181D] hover:bg-[#1E2027] disabled:opacity-60 px-3 py-1.5 font-mono text-[11px] text-[#F7F8F8] transition-colors duration-150 cursor-pointer"
                  >
                    {resettingSandbox ? (
                      <Loader2 className="w-3 h-3 animate-spin" />
                    ) : (
                      <RefreshCw className="w-3 h-3" />
                    )}
                    <span>{resettingSandbox ? "Resetting..." : "Reset Sandbox"}</span>
                  </button>
                </div>

                {resetFeedback && (
                  <div
                    className={`py-2.5 font-mono text-[11px] ${
                      resetFeedback.type === "error" ? "text-rose-300" : "text-emerald-300"
                    }`}
                  >
                    {resetFeedback.text}
                  </div>
                )}

                <ToggleRow
                  id="toggle-file-approval"
                  label="Require Diff Approval on File Writes"
                  description="Pause and show a unified diff before applying AI file writes."
                  checked={draft.requireFileApproval}
                  onChange={(val) =>
                    setDraft((prev) => ({ ...prev, requireFileApproval: val }))
                  }
                />

                <ToggleRow
                  id="toggle-shell-approval"
                  label="Require Approval on Shell Commands"
                  description="Prompt for explicit approval before executing AI sandbox commands."
                  checked={draft.requireShellApproval}
                  onChange={(val) =>
                    setDraft((prev) => ({ ...prev, requireShellApproval: val }))
                  }
                />

                <ToggleRow
                  id="toggle-java-sync"
                  label="Auto-Sync Java Public Class Filenames"
                  description="Rename .java files automatically when their public class declaration changes."
                  checked={draft.autoSyncJava}
                  onChange={(val) =>
                    setDraft((prev) => ({ ...prev, autoSyncJava: val }))
                  }
                />
              </div>
            )}

            {activeTab === "editor" && (
              <div className="divide-y divide-white/[0.08]">
                <div className="pb-4 space-y-2">
                  <div className="font-medium text-[#F7F8F8]">Editor Font Size</div>
                  <p className="text-[11px] text-[#62666D]">
                    Applied immediately to the Monaco code editor.
                  </p>
                  <div className="grid grid-cols-4 gap-2 pt-1">
                    {[12, 13, 14, 15].map((size) => {
                      const active = Number(draft.fontSize) === size;
                      return (
                        <button
                          key={size}
                          type="button"
                          onClick={() => setDraft((prev) => ({ ...prev, fontSize: size }))}
                          className={`rounded border py-1.5 font-mono text-xs transition-colors duration-150 cursor-pointer ${
                            active
                              ? "border-white/30 bg-white/[0.10] text-[#F7F8F8]"
                              : "border-white/[0.08] bg-[#16181D] text-[#8A8F98] hover:text-[#F7F8F8]"
                          }`}
                        >
                          {size}px
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="py-4 space-y-2">
                  <div className="font-medium text-[#F7F8F8]">Tab Size</div>
                  <div className="grid grid-cols-2 gap-2 pt-1">
                    {[2, 4].map((spaces) => {
                      const active = Number(draft.tabSize) === spaces;
                      return (
                        <button
                          key={spaces}
                          type="button"
                          onClick={() => setDraft((prev) => ({ ...prev, tabSize: spaces }))}
                          className={`rounded border py-1.5 font-mono text-xs transition-colors duration-150 cursor-pointer ${
                            active
                              ? "border-white/30 bg-white/[0.10] text-[#F7F8F8]"
                              : "border-white/[0.08] bg-[#16181D] text-[#8A8F98] hover:text-[#F7F8F8]"
                          }`}
                        >
                          {spaces} spaces
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="pt-4">
                  <ToggleRow
                    id="toggle-autosave-run"
                    label="Auto-Save Dirty Files Before Sandbox Run"
                    description="Persist editor changes to /workspace automatically when clicking Run."
                    checked={draft.autoSaveBeforeRun}
                    onChange={(val) =>
                      setDraft((prev) => ({ ...prev, autoSaveBeforeRun: val }))
                    }
                  />
                </div>
              </div>
            )}

            {activeTab === "account" && (
              <div className="divide-y divide-white/[0.08]">
                <div className="pb-4 flex items-center gap-3">
                  <div className="w-10 h-10 rounded-md border border-white/[0.12] bg-[#16181D] text-[#F7F8F8] flex items-center justify-center font-mono text-sm font-medium shrink-0">
                    {session?.initials || "CP"}
                  </div>
                  <div className="min-w-0 space-y-0.5">
                    <div className="text-sm font-medium text-[#F7F8F8] truncate">
                      {session?.name || "Authenticated Developer"}
                    </div>
                    <div className="font-mono text-[11px] text-[#8A8F98] truncate">
                      {session?.email || "Not available"}
                    </div>
                  </div>
                </div>

                <div className="py-4 flex items-center justify-between">
                  <span className="text-[#8A8F98]">Authentication Provider</span>
                  <span className="inline-flex items-center rounded border border-white/[0.08] bg-[#16181D] px-2 py-0.5 font-mono text-[11px] text-[#F7F8F8]">
                    {providerLabel}
                  </span>
                </div>

                {onSignOut && (
                  <div className="pt-4 flex items-center justify-between">
                    <span className="text-[#8A8F98]">Session</span>
                    <button
                      type="button"
                      onClick={() => {
                        onClose();
                        onSignOut();
                      }}
                      className="inline-flex items-center gap-1.5 rounded border border-rose-500/25 bg-rose-500/10 hover:bg-rose-500/20 px-3 py-1.5 text-xs font-medium text-rose-300 transition-colors duration-150 cursor-pointer"
                    >
                      <LogOut className="w-3.5 h-3.5" />
                      <span>Sign Out</span>
                    </button>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>

        {/* Footer */}
        <div className="px-4 py-3 border-t border-white/[0.08] bg-[#08090A]/50 flex items-center justify-between shrink-0">
          <span className="font-mono text-[11px] text-[#62666D]">
            Preferences stored locally in browser
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded border border-white/[0.08] bg-white/[0.04] hover:bg-white/[0.08] px-3 py-1.5 text-xs text-[#D0D6E0] transition-colors duration-150 cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={handleSave}
              className="rounded bg-[#F7F8F8] text-[#08090A] hover:bg-white px-3.5 py-1.5 text-xs font-medium transition-colors duration-150 cursor-pointer"
            >
              Save Changes
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
