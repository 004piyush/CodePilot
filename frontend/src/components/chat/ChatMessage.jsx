function renderFormattedProse(text) {
  if (!text) return null;
  const segments = String(text).split(/(`[^`\n]+`)/g);
  return segments.map((part, idx) => {
    if (part.startsWith("`") && part.endsWith("`") && part.length >= 2) {
      return (
        <code
          key={idx}
          className="font-mono text-[11px] bg-white/[0.06] px-1.5 py-0.5 rounded text-[#F7F8F8]"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}

export default function ChatMessage({ message }) {
  const isUser = message.sender === "user";

  return (
    <div className="py-3 px-4 space-y-1.5">
      <div className="flex items-center justify-between gap-2">
        <span
          className={`text-[11px] font-medium ${
            isUser ? "text-[#F7F8F8]" : "text-[#8A8F98]"
          }`}
        >
          {isUser ? "You" : "CodePilot"}
        </span>
        {message.time && (
          <span className="font-mono text-[10px] text-[#62666D]">
            {message.time}
          </span>
        )}
      </div>

      {isUser ? (
        <div className="bg-white/[0.04] border border-white/[0.08] rounded-md px-3 py-2 text-xs text-[#F7F8F8] leading-relaxed whitespace-pre-wrap break-words">
          {message.text}
        </div>
      ) : (
        <div className="text-xs leading-relaxed text-[#D0D6E0] whitespace-pre-wrap break-words">
          {renderFormattedProse(message.text)}
        </div>
      )}
    </div>
  );
}
