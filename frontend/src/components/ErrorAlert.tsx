import { AlertCircle, RefreshCw } from "lucide-react";

export function ErrorAlert({
  title = "Something went wrong",
  message,
  onRetry,
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div
      role="alert"
      className="flex flex-col justify-between gap-3 rounded-2xl border border-[#EF4444]/40 bg-[#EF4444]/10 p-4 sm:flex-row sm:items-center"
    >
      <div className="flex items-start gap-3">
        <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-[#EF4444]" />
        <div>
          <p className="text-sm font-semibold text-[#F8FAFC]">{title}</p>
          <p className="mt-0.5 text-sm text-[#FCA5A5]">{message}</p>
        </div>
      </div>
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex shrink-0 items-center gap-2 rounded-xl border border-[#EF4444]/40 bg-[#202032] px-3 py-1.5 text-xs font-medium text-[#F8FAFC] hover:bg-[#EF4444]/20"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Retry
        </button>
      ) : null}
    </div>
  );
}
