import { Play, Terminal as TerminalIcon, Trash2 } from "lucide-react";

const EXIT_CODE_REGEX = /\[Process exited with code (-?\d+)\]/;

export default function Terminal({
  output = [],
  onRunCode,
  onClearTerminal = null,
  sandboxStatus = "connected", // "connected" | "disconnected" | "checking"
  isRunning = false,
}) {
  const canRun = sandboxStatus === "connected" && !isRunning;

  return (
    <div className="h-full bg-[#08090A] flex flex-col">
      {/* Terminal Toolbar */}
      <div className="h-8 border-y border-white/[0.08] bg-[#0F1012] px-3 flex items-center justify-between shrink-0 select-none">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="flex items-center gap-1.5 text-[11px] font-mono text-[#8A8F98] truncate">
            <TerminalIcon className="w-3.5 h-3.5 text-[#62666D] shrink-0" />
            <span className="truncate">SANDBOX TERMINAL • /workspace</span>
          </div>

          {sandboxStatus === "connected" ? (
            <span className="hidden sm:inline-flex items-center gap-1.5 rounded border border-emerald-500/20 bg-emerald-500/[0.08] px-1.5 py-0.5 font-mono text-[10px] text-emerald-400/90">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-400/90" />
              <span>Ready</span>
            </span>
          ) : sandboxStatus === "disconnected" ? (
            <span className="hidden sm:inline-flex items-center gap-1.5 rounded border border-rose-500/20 bg-rose-500/[0.08] px-1.5 py-0.5 font-mono text-[10px] text-rose-400/90">
              <span className="h-1.5 w-1.5 rounded-full bg-rose-400/90" />
              <span>Offline</span>
            </span>
          ) : (
            <span className="hidden sm:inline-flex items-center gap-1.5 rounded border border-white/[0.08] bg-white/[0.04] px-1.5 py-0.5 font-mono text-[10px] text-[#62666D]">
              <span className="h-1.5 w-1.5 rounded-full bg-[#62666D]" />
              <span>Connecting</span>
            </span>
          )}
        </div>

        <div className="flex items-center gap-1.5 shrink-0">
          {onClearTerminal && (
            <button
              type="button"
              onClick={onClearTerminal}
              title="Clear terminal output"
              className="inline-flex items-center gap-1 rounded px-2 py-0.5 font-mono text-[11px] text-[#8A8F98] hover:text-[#F7F8F8] hover:bg-white/[0.06] transition-colors duration-150 cursor-pointer"
            >
              <Trash2 className="w-3 h-3" />
              <span>Clear</span>
            </button>
          )}

          <button
            type="button"
            onClick={onRunCode}
            disabled={!canRun}
            className={`inline-flex items-center gap-1.5 text-[11px] font-medium px-2.5 py-0.5 rounded transition-colors duration-150 ${
              canRun
                ? "bg-[#F7F8F8] text-[#08090A] hover:bg-white cursor-pointer"
                : "bg-white/[0.04] border border-white/[0.08] text-[#62666D] cursor-not-allowed"
            }`}
          >
            <Play className="w-2.5 h-2.5 fill-current" />
            <span>{isRunning ? "Running..." : "Run"}</span>
          </button>
        </div>
      </div>

      {/* Output Console Logs */}
      <div className="flex-1 p-3 font-mono text-xs leading-5 overflow-y-auto space-y-1 text-[#D0D6E0] select-text">
        {output.length === 0 ? (
          <div className="text-[#62666D]">$ # Terminal cleared.</div>
        ) : (
          output.map((line, idx) => {
            const exitMatch = line.match(EXIT_CODE_REGEX);
            if (exitMatch) {
              const code = Number(exitMatch[1]);
              const isZero = code === 0;
              return (
                <div key={idx} className="flex items-center gap-2 pt-0.5">
                  <span
                    className={`inline-flex items-center rounded border px-1.5 py-0.5 font-mono text-[10px] ${
                      isZero
                        ? "border-emerald-500/20 bg-emerald-500/[0.08] text-emerald-400/90"
                        : "border-rose-500/20 bg-rose-500/[0.08] text-rose-400/90"
                    }`}
                  >
                    exit {code}
                  </span>
                  <span className="text-[#62666D] text-[11px]">
                    {isZero ? "Completed cleanly" : "Exited with error"}
                  </span>
                </div>
              );
            }

            return (
              <div
                key={idx}
                className={`whitespace-pre-wrap break-all ${
                  line.startsWith("$") ? "text-[#8A8F98]" : "text-[#D0D6E0]"
                }`}
              >
                {line}
              </div>
            );
          })
        )}

        <div className="flex items-center gap-1.5 text-[#62666D] pt-0.5">
          <span>$</span>
          <span className="w-1.5 h-3.5 bg-[#62666D] inline-block" />
        </div>
      </div>
    </div>
  );
}
