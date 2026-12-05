export default function DiffViewer({ diff }) {
  if (!diff) return null;

  const lines = String(diff)
    .replace(/\r\n/g, "\n")
    .trimEnd()
    .split("\n")
    .filter((line) => line !== "");

  return (
    <div className="rounded border border-white/[0.08] bg-[#08090A] font-mono text-[11px] leading-4 overflow-x-auto max-h-56 overflow-y-auto">
      <div className="py-1">
        {lines.map((line, idx) => {
          const isHeader =
            line.startsWith("---") || line.startsWith("+++") || line.startsWith("@@");
          const isAddition = !isHeader && line.startsWith("+");
          const isDeletion = !isHeader && line.startsWith("-");

          let rowStyle = "text-[#8A8F98]";
          if (isHeader) {
            rowStyle = "text-[#62666D]";
          } else if (isAddition) {
            rowStyle = "bg-emerald-500/10 text-emerald-300";
          } else if (isDeletion) {
            rowStyle = "bg-rose-500/10 text-rose-300";
          }

          return (
            <div key={idx} className={`px-2.5 py-[1px] whitespace-pre ${rowStyle}`}>
              {line || " "}
            </div>
          );
        })}
      </div>
    </div>
  );
}
