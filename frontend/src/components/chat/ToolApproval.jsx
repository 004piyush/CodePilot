import { Check, ShieldAlert, X } from "lucide-react";
import DiffViewer from "./DiffViewer";

export default function ToolApproval({
  command,
  toolName = null,
  diff = null,
  onApprove,
  onReject,
}) {
  return (
    <div className="rounded-md border border-amber-500/25 bg-[#141518] p-3 text-xs space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 font-medium text-[#F7F8F8]">
          <ShieldAlert className="w-3.5 h-3.5 text-amber-400/90 shrink-0" />
          <span>Approval Required</span>
        </div>
        <span className="rounded border border-amber-500/20 bg-amber-500/[0.08] px-1.5 py-0.5 font-mono text-[10px] text-amber-400/90">
          {toolName || "HITL Gate"}
        </span>
      </div>

      {command && (
        <div className="rounded border border-white/[0.08] bg-[#08090A] px-2.5 py-1.5 font-mono text-[11px] text-[#D0D6E0] break-all">
          {command}
        </div>
      )}

      {diff && <DiffViewer diff={diff} />}

      <div className="flex items-center justify-end gap-2 pt-0.5">
        <button
          type="button"
          onClick={onReject}
          className="inline-flex items-center gap-1 bg-white/[0.04] border border-white/[0.08] text-[#8A8F98] hover:text-[#F7F8F8] hover:bg-white/[0.08] text-xs px-2.5 py-1 rounded transition-colors duration-150 cursor-pointer"
        >
          <X className="w-3 h-3" />
          <span>Reject</span>
        </button>
        <button
          type="button"
          onClick={onApprove}
          className="inline-flex items-center gap-1 bg-[#F7F8F8] text-[#08090A] hover:bg-white text-xs font-medium px-2.5 py-1 rounded transition-colors duration-150 cursor-pointer"
        >
          <Check className="w-3 h-3" />
          <span>Approve</span>
        </button>
      </div>
    </div>
  );
}
