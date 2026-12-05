import { useState } from "react";
import {
  ArrowRight,
  Check,
  Cpu,
  FileCode2,
  RotateCcw,
  ShieldCheck,
  Terminal,
} from "lucide-react";
import BrandMark from "./BrandMark";

const CAPABILITY_PILLARS = [
  {
    id: "architecture",
    title: "Local Agent Loop & Intent Routing",
    spec: "FastAPI · Ollama",
    description:
      "Routes conversational prompts directly while guarding workspace mutations and sandbox runs behind deterministic intent parsers and code sanitization.",
    tags: ["qwen2.5-coder:1.5b", "Zero cloud egress", "Context-trimmed history"],
    icon: Cpu,
  },
  {
    id: "sandbox",
    title: "Ephemeral Docker Sandbox Runtime",
    spec: "Ubuntu 24.04",
    description:
      "Compiles and executes Python, Java, and Node.js workloads strictly inside an isolated /workspace container with deterministic runtime mapping.",
    tags: ["python3 · java · node", "Scoped /workspace I/O", "Stdout/stderr stream"],
    icon: Terminal,
  },
  {
    id: "security",
    title: "Human-in-the-Loop Security Gate",
    spec: "SENSITIVE_TOOLS",
    description:
      "Every file write and shell command pauses at an explicit approval checkpoint so engineers review unified diffs and exact commands before execution.",
    tags: ["write_workspace_file", "execute_sandbox_command", "Approve / Reject"],
    icon: ShieldCheck,
  },
];

export default function LandingLogin({ onOpenWorkspace }) {
  const [simulationState, setSimulationState] = useState("pending"); // "pending" | "executed"
  const isExecuted = simulationState === "executed";

  const toggleSimulation = () => {
    setSimulationState((prev) => (prev === "pending" ? "executed" : "pending"));
  };

  const scrollToSection = (id) => {
    const el = document.getElementById(id);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  };

  const focusRing =
    "focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-white/40";
  const primaryButton =
    "inline-flex items-center justify-center gap-2 rounded-md bg-[#F7F8F8] text-[#08090A] hover:bg-white font-medium transition-colors duration-150 cursor-pointer";
  const secondaryButton =
    "inline-flex items-center justify-center gap-2 rounded-md bg-white/[0.04] border border-white/[0.08] text-[#D0D6E0] hover:bg-white/[0.08] hover:border-white/[0.12] font-medium transition-colors duration-150 cursor-pointer";

  return (
    <div className="min-h-screen w-full bg-[#08090A] text-[#F7F8F8] overflow-x-hidden">
      {/* Top Navigation Bar */}
      <header className="sticky top-0 z-30 border-b border-white/[0.08] bg-[#08090A]/90 backdrop-blur-md">
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between gap-3 px-4 sm:px-6">
          {/* Left: Brand */}
          <a
            href="#top"
            className={`flex shrink-0 items-center gap-2.5 rounded-md ${focusRing}`}
          >
            <BrandMark />
            <span className="font-display text-sm font-semibold tracking-[-0.02em] text-[#F7F8F8] whitespace-nowrap">
              CodePilot AI
            </span>
            <span className="hidden lg:inline-flex items-center rounded border border-white/[0.08] bg-[#0F1012] px-1.5 py-0.5 font-mono text-[11px] text-[#62666D] whitespace-nowrap">
              local-ide
            </span>
          </a>

          {/* Center Links + Open Workspace Action */}
          <nav className="flex items-center gap-4 sm:gap-6 text-sm shrink-0">
            <div className="hidden md:flex items-center gap-6">
              {[
                { label: "Architecture", id: "architecture" },
                { label: "Sandbox", id: "sandbox" },
                { label: "Security", id: "security" },
              ].map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => scrollToSection(item.id)}
                  className={`rounded px-1.5 py-1 text-[#8A8F98] hover:text-[#F7F8F8] transition-colors duration-150 cursor-pointer whitespace-nowrap ${focusRing}`}
                >
                  {item.label}
                </button>
              ))}
            </div>

            <button
              type="button"
              onClick={onOpenWorkspace}
              className={`${primaryButton} px-3.5 py-1.5 text-xs sm:text-sm whitespace-nowrap ${focusRing}`}
            >
              <span>Open Workspace</span>
              <ArrowRight className="h-3.5 w-3.5 shrink-0" />
            </button>
          </nav>
        </div>
      </header>

      {/* Main Split-Screen Hero */}
      <main id="top" className="mx-auto max-w-6xl px-4 pt-12 pb-16 sm:px-6 lg:pt-20">
        <div className="grid grid-cols-1 items-center gap-10 lg:grid-cols-12 lg:gap-12">
          {/* Left Column: Clean Editorial Hero */}
          <section className="lg:col-span-6 space-y-6">
            <div className="inline-flex items-center gap-2 rounded border border-white/[0.08] bg-[#0F1012] px-2.5 py-1 font-mono text-xs text-[#8A8F98]">
              <span>Local Ollama · Docker /workspace · HITL-gated</span>
            </div>

            <div className="space-y-4">
              <h1 className="font-display text-3xl sm:text-4xl font-medium tracking-[-0.03em] leading-[1.15] text-[#F7F8F8]">
                Autonomous coding, unified diffs, and sandboxed execution—built for local velocity.
              </h1>
              <p className="max-w-[52ch] text-sm leading-relaxed text-[#8A8F98]">
                Inspect workspace files, generate multi-language code, and approve Docker sandbox
                commands from one calm, privacy-first web IDE.
              </p>
            </div>

            {/* Clean Primary & Secondary Hero Actions */}
            <div className="flex flex-wrap items-center gap-2.5 pt-1">
              <button
                type="button"
                onClick={onOpenWorkspace}
                className={`${primaryButton} px-4 py-2 text-sm ${focusRing}`}
              >
                <Terminal className="h-4 w-4" />
                <span>Open Workspace</span>
              </button>

              <button
                type="button"
                onClick={() => scrollToSection("architecture")}
                className={`${secondaryButton} px-4 py-2 text-sm ${focusRing}`}
              >
                <span>Explore Architecture</span>
              </button>
            </div>
          </section>

          {/* Right Column: Linear-Style HITL Diff & Sandbox Queue Card */}
          <section className="lg:col-span-6">
            <div className="rounded-lg border border-white/[0.08] bg-[#0F1012] overflow-hidden">
              {/* Card Header */}
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/[0.08] px-4 py-3">
                <div>
                  <h2 className="text-sm font-medium tracking-[-0.01em] text-[#F7F8F8]">
                    HITL Diff &amp; Sandbox Queue
                  </h2>
                  <p className="text-xs text-[#62666D]">
                    /workspace · Ubuntu 24.04 · qwen2.5-coder:1.5b
                  </p>
                </div>

                <button
                  type="button"
                  onClick={toggleSimulation}
                  aria-pressed={isExecuted}
                  className={`${secondaryButton} px-2.5 py-1 font-mono text-xs ${focusRing}`}
                >
                  {isExecuted ? (
                    <>
                      <RotateCcw className="h-3 w-3" />
                      <span>Reset</span>
                    </>
                  ) : (
                    <>
                      <Check className="h-3 w-3" />
                      <span>Simulate Approval</span>
                    </>
                  )}
                </button>
              </div>

              {/* Queue Rows */}
              <div className="divide-y divide-white/[0.08]">
                <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 hover:bg-[#16181D]/60 transition-colors duration-150">
                  <div className="flex items-center gap-2 min-w-0">
                    <FileCode2 className="h-3.5 w-3.5 shrink-0 text-[#8A8F98]" />
                    <span className="font-mono text-xs text-[#F7F8F8] truncate">
                      WRITE_WORKSPACE_FILE
                    </span>
                    <span className="font-mono text-xs text-[#62666D]">main.py</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[11px] text-[#8A8F98]">
                      <span className="text-emerald-400/90">+4</span>{" "}
                      <span className="text-rose-400/90">-1</span>
                    </span>
                    <span
                      className={`inline-flex items-center rounded border px-2 py-0.5 font-mono text-[11px] transition-colors duration-150 ease-out ${
                        isExecuted
                          ? "border-emerald-500/20 bg-emerald-500/[0.08] text-emerald-400/90"
                          : "border-amber-500/20 bg-amber-500/[0.08] text-amber-400/90"
                      }`}
                    >
                      {isExecuted ? "Applied to /workspace" : "Pending Review"}
                    </span>
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 hover:bg-[#16181D]/60 transition-colors duration-150">
                  <div className="flex items-center gap-2 min-w-0">
                    <Terminal className="h-3.5 w-3.5 shrink-0 text-[#8A8F98]" />
                    <span className="font-mono text-xs text-[#F7F8F8] truncate">
                      EXECUTE_SANDBOX
                    </span>
                    <span className="font-mono text-xs text-[#62666D]">python3 main.py</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[11px] text-[#62666D]">
                      Ubuntu 24.04
                    </span>
                    <span
                      className={`inline-flex items-center rounded border px-2 py-0.5 font-mono text-[11px] transition-colors duration-150 ease-out ${
                        isExecuted
                          ? "border-emerald-500/20 bg-emerald-500/[0.08] text-emerald-400/90"
                          : "border-white/[0.08] bg-[#16181D] text-[#8A8F98]"
                      }`}
                    >
                      {isExecuted ? "exit 0 · 14ms" : "Queued"}
                    </span>
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 hover:bg-[#16181D]/60 transition-colors duration-150">
                  <div className="flex items-center gap-2 min-w-0">
                    <Cpu className="h-3.5 w-3.5 shrink-0 text-[#8A8F98]" />
                    <span className="font-mono text-xs text-[#F7F8F8] truncate">
                      LOCAL_OLLAMA
                    </span>
                    <span className="font-mono text-xs text-[#62666D]">
                      qwen2.5-coder:1.5b
                    </span>
                  </div>
                  <span className="inline-flex items-center rounded border border-white/[0.08] bg-[#16181D] px-2 py-0.5 font-mono text-[11px] text-[#8A8F98]">
                    Local host
                  </span>
                </div>
              </div>

              {/* Compact Unified Diff Snippet */}
              <div className="border-t border-white/[0.08] bg-[#08090A]">
                <div className="flex items-center justify-between border-b border-white/[0.08] px-4 py-2 font-mono text-xs">
                  <span className="text-[#8A8F98]">/workspace/main.py</span>
                  <span
                    className={`transition-colors duration-150 ease-out ${
                      isExecuted ? "text-emerald-400/90" : "text-amber-400/90"
                    }`}
                  >
                    {isExecuted ? "Patch verified" : "Awaiting approval"}
                  </span>
                </div>
                <div className="px-4 py-3 font-mono text-xs leading-relaxed overflow-x-auto space-y-0.5">
                  <div className="text-[#62666D]">@@ -12,4 +12,7 @@ def compute_metrics(values):</div>
                  <div className="rounded bg-rose-500/[0.08] px-2 py-0.5 text-rose-300/90">
                    - return sum(values) / len(values)
                  </div>
                  <div className="rounded bg-emerald-500/[0.08] px-2 py-0.5 text-emerald-300/90">
                    + if not values:
                  </div>
                  <div className="rounded bg-emerald-500/[0.08] px-2 py-0.5 text-emerald-300/90">
                    +     return 0.0
                  </div>
                  <div className="rounded bg-emerald-500/[0.08] px-2 py-0.5 text-emerald-300/90">
                    + return round(sum(values) / len(values), 4)
                  </div>
                </div>
              </div>

              {/* Bottom Gate Footer */}
              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/[0.08] bg-[#0F1012] px-4 py-2.5 text-xs">
                <span className="text-[#8A8F98]">
                  {isExecuted
                    ? "HITL Security Gate: Applied to /workspace and verified in sandbox"
                    : "HITL Security Gate: 1 sensitive file mutation awaiting review"}
                </span>
                <button
                  type="button"
                  onClick={toggleSimulation}
                  className={`font-mono text-xs text-[#F7F8F8] hover:underline underline-offset-4 cursor-pointer rounded px-1 ${focusRing}`}
                >
                  {isExecuted ? "Reset State" : "Approve & Apply"}
                </button>
              </div>
            </div>
          </section>
        </div>

        {/* Below-the-fold Architecture, Sandbox & Security Specifications */}
        <section className="mt-16 grid grid-cols-1 gap-4 md:grid-cols-3">
          {CAPABILITY_PILLARS.map((item) => {
            const Icon = item.icon;
            return (
              <div
                key={item.id}
                id={item.id}
                className="scroll-mt-20 rounded-lg border border-white/[0.08] bg-[#0F1012] p-4 sm:p-5"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Icon className="h-4 w-4 text-[#8A8F98]" />
                    <h3 className="text-sm font-medium tracking-[-0.01em] text-[#F7F8F8]">
                      {item.title}
                    </h3>
                  </div>
                </div>

                <div className="mt-2">
                  <span className="inline-flex rounded border border-white/[0.08] bg-[#16181D] px-1.5 py-0.5 font-mono text-[11px] text-[#8A8F98]">
                    {item.spec}
                  </span>
                </div>

                <p className="mt-2.5 text-sm leading-relaxed text-[#8A8F98]">
                  {item.description}
                </p>

                <div className="mt-3 flex flex-wrap gap-1.5">
                  {item.tags.map((tag) => (
                    <span
                      key={tag}
                      className="rounded border border-white/[0.08] bg-[#08090A] px-2 py-0.5 font-mono text-[11px] text-[#62666D]"
                    >
                      {tag}
                    </span>
                  ))}
                </div>
              </div>
            );
          })}
        </section>
      </main>
    </div>
  );
}
