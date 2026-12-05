import { useState, useRef, useEffect } from "react";
import { CornerDownLeft, Loader2, Sparkles } from "lucide-react";
import ChatMessage from "./ChatMessage";
import ToolApproval from "./ToolApproval";

export default function ChatPanel({
  messages,
  pendingApproval,
  isLoading,
  onApproveTool,
  onRejectTool,
  onSendMessage,
}) {
  const [inputText, setInputText] = useState("");
  const timelineEndRef = useRef(null);

  useEffect(() => {
    timelineEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, pendingApproval, isLoading]);

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!inputText.trim() || isLoading) return;
    onSendMessage(inputText);
    setInputText("");
  };

  return (
    <div className="h-full bg-[#0F1012] border-l border-white/[0.08] flex flex-col">
      {/* Header */}
      <div className="h-9 border-b border-white/[0.08] px-3.5 flex items-center justify-between shrink-0 select-none">
        <div className="flex items-center gap-2">
          <Sparkles className="w-3.5 h-3.5 text-[#8A8F98]" />
          <span className="text-xs font-medium text-[#F7F8F8]">AI Agent</span>
        </div>
        <span className="font-mono text-[11px] text-[#62666D]">HITL</span>
      </div>

      {/* Activity Stream */}
      <div className="flex-1 overflow-y-auto divide-y divide-white/[0.06]">
        {messages.map((msg, idx) => (
          <ChatMessage key={msg.id || idx} message={msg} />
        ))}

        {pendingApproval && pendingApproval.status === "pending" && (
          <div className="p-3">
            <ToolApproval
              command={pendingApproval.command}
              toolName={pendingApproval.toolName}
              diff={pendingApproval.diff}
              onApprove={onApproveTool}
              onReject={onRejectTool}
            />
          </div>
        )}

        {isLoading && (
          <div className="py-3 px-4 flex items-center gap-2 text-xs font-mono text-[#8A8F98]">
            <Loader2 className="w-3.5 h-3.5 animate-spin text-[#62666D]" />
            <span>Thinking...</span>
          </div>
        )}

        <div ref={timelineEndRef} />
      </div>

      {/* Composer */}
      <div className="p-3 border-t border-white/[0.08] bg-[#0F1012] shrink-0">
        <form
          onSubmit={handleSubmit}
          className="flex items-center gap-2 bg-[#141518] border border-white/[0.08] focus-within:border-white/[0.2] rounded-md px-3 py-2 transition-colors duration-150"
        >
          <input
            type="text"
            value={inputText}
            onChange={(e) => setInputText(e.target.value)}
            placeholder="Ask CodePilot to inspect, edit, or run..."
            className="bg-transparent text-xs text-[#F7F8F8] placeholder-[#62666D] outline-none flex-1 min-w-0"
          />
          <button
            type="submit"
            disabled={!inputText.trim() || isLoading}
            aria-label="Send message"
            className="inline-flex items-center gap-1 rounded border border-white/[0.08] bg-[#08090A] px-1.5 py-0.5 font-mono text-[10px] text-[#62666D] hover:text-[#F7F8F8] hover:border-white/[0.15] transition-colors duration-150 disabled:opacity-50 cursor-pointer shrink-0"
          >
            <span>Enter</span>
            <CornerDownLeft className="w-2.5 h-2.5" />
          </button>
        </form>
      </div>
    </div>
  );
}
