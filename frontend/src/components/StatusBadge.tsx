import { statusTone } from "../utils/format";

interface StatusBadgeProps {
  status: string;
  label?: string;
}

const TONE_CLASSES: Record<ReturnType<typeof statusTone>, string> = {
  success: "border-[#22C55E]/40 bg-[#22C55E]/15 text-[#22C55E]",
  error: "border-[#EF4444]/40 bg-[#EF4444]/15 text-[#EF4444]",
  warning: "border-[#F59E0B]/40 bg-[#F59E0B]/15 text-[#FBBF24]",
  info: "border-[#22D3EE]/40 bg-[#22D3EE]/15 text-[#22D3EE]",
  neutral: "border-[#94A3B8]/30 bg-[#202032] text-[#94A3B8]",
};

export function StatusBadge({ status, label }: StatusBadgeProps) {
  const tone = statusTone(status);
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize tracking-wide ${TONE_CLASSES[tone]}`}
    >
      {label ?? status.replace(/_/g, " ")}
    </span>
  );
}
