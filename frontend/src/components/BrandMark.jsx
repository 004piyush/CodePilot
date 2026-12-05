import { Terminal } from "lucide-react";

export default function BrandMark({ size = "md" }) {
  const boxSize = size === "sm" ? "h-5 w-5 rounded" : "h-7 w-7 rounded-md";
  const iconSize = size === "sm" ? "h-3 w-3" : "h-3.5 w-3.5";

  return (
    <div
      className={`flex shrink-0 items-center justify-center border border-white/[0.12] bg-[#16181D] text-[#F7F8F8] ${boxSize}`}
    >
      <Terminal className={iconSize} />
    </div>
  );
}
