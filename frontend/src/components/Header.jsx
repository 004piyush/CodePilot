import { useState } from "react";
import { LogOut, Settings, Terminal } from "lucide-react";

export default function Header({
  sandboxStatus = "connected",
  session = null,
  onSignOut = null,
  activeFile = null,
  activeModel = "qwen2.5-coder:1.5b",
  onOpenSettings = null,
}) {
  const [imgError, setImgError] = useState(false);
  const showAvatarImg = Boolean(session?.picture) && !imgError;

  return (
    <header className="h-10 border-b border-white/[0.08] bg-[#08090A] flex items-center justify-between px-3 sm:px-4 z-10 shrink-0 select-none">
      {/* Left: Workspace Breadcrumb */}
      <div className="flex items-center gap-2 min-w-0 text-xs">
        <div className="flex h-5 w-5 shrink-0 items-center justify-center rounded border border-white/[0.12] bg-[#16181D] text-[#F7F8F8]">
          <Terminal className="w-3 h-3" />
        </div>
        <span className="font-display font-medium tracking-[-0.01em] text-[#F7F8F8] whitespace-nowrap">
          CodePilot AI
        </span>
        <span className="text-[#62666D]">/</span>
        <span className="font-mono text-[11px] text-[#8A8F98] whitespace-nowrap">
          workspace
        </span>
        {activeFile && (
          <>
            <span className="hidden sm:inline text-[#62666D]">/</span>
            <span className="hidden sm:inline font-mono text-[11px] text-[#F7F8F8] truncate max-w-[180px]">
              {activeFile}
            </span>
          </>
        )}
      </div>

      {/* Center: Model & Sandbox Status */}
      <div className="hidden md:flex items-center gap-2">
        <span
          data-testid="active-model-pill"
          className="font-mono text-[11px] text-[#8A8F98] bg-white/[0.04] border border-white/[0.08] px-2 py-0.5 rounded"
        >
          {activeModel || "qwen2.5-coder:1.5b"}
        </span>

        {sandboxStatus === "connected" ? (
          <span className="inline-flex items-center gap-1.5 rounded border border-emerald-500/20 bg-emerald-500/[0.08] px-2 py-0.5 font-mono text-[11px] text-emerald-400/90">
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-400/90" />
            <span>Docker: Connected</span>
          </span>
        ) : sandboxStatus === "disconnected" ? (
          <span className="inline-flex items-center gap-1.5 rounded border border-rose-500/20 bg-rose-500/[0.08] px-2 py-0.5 font-mono text-[11px] text-rose-400/90">
            <span className="h-1.5 w-1.5 rounded-full bg-rose-400/90" />
            <span>Docker: Offline</span>
          </span>
        ) : (
          <span className="inline-flex items-center gap-1.5 rounded border border-white/[0.08] bg-white/[0.04] px-2 py-0.5 font-mono text-[11px] text-[#62666D]">
            <span className="h-1.5 w-1.5 rounded-full bg-[#62666D]" />
            <span>Checking Sandbox</span>
          </span>
        )}
      </div>

      {/* Right: Authenticated Google Profile & Sign Out */}
      <div className="flex items-center gap-2 shrink-0">
        {session?.email && (
          <span
            title={session.name ? `${session.name} (${session.email})` : session.email}
            className="hidden sm:inline-flex items-center rounded border border-white/[0.08] bg-[#0F1012] px-2 py-0.5 font-mono text-[11px] text-[#8A8F98] truncate max-w-[180px]"
          >
            {session.email}
          </span>
        )}
        <button
          type="button"
          onClick={() => onOpenSettings && onOpenSettings()}
          aria-label="Open Settings"
          title="Settings (⌘,)"
          className="text-[#8A8F98] hover:text-[#F7F8F8] p-1 rounded hover:bg-white/[0.06] transition-colors duration-150 cursor-pointer"
        >
          <Settings className="w-3.5 h-3.5" />
        </button>
        {showAvatarImg ? (
          <img
            src={session.picture}
            alt={session?.name || session?.email || "User avatar"}
            referrerPolicy="no-referrer"
            onError={() => setImgError(true)}
            title={session?.email || "Signed-in Google user"}
            className="w-6 h-6 rounded border border-white/[0.12] bg-[#16181D] object-cover"
          />
        ) : (
          <div
            title={session?.email || "Signed-in Google user"}
            className="w-6 h-6 rounded border border-white/[0.12] bg-[#16181D] text-[#F7F8F8] flex items-center justify-center font-mono text-[11px] font-medium"
          >
            {session?.initials || "CP"}
          </div>
        )}
        {onSignOut && (
          <button
            type="button"
            onClick={onSignOut}
            title="Sign Out"
            className="inline-flex items-center gap-1.5 rounded px-2 py-1 text-xs text-[#8A8F98] hover:bg-white/[0.06] hover:text-[#F7F8F8] transition-colors duration-150 cursor-pointer"
          >
            <LogOut className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Sign Out</span>
          </button>
        )}
      </div>
    </header>
  );
}
