import { AlertTriangle, Inbox, Info, Loader2, RefreshCw } from "lucide-react";

export function LoadingState({ message = "Loading WILDLINK AI telemetry..." }) {
  return (
    <div
      className="flex flex-col items-center justify-center rounded-2xl border border-moss-200 bg-white p-10 text-center shadow-sm"
      role="status"
      aria-live="polite"
    >
      <Loader2 className="h-8 w-8 animate-spin text-emerald-600" aria-hidden="true" />
      <p className="mt-3 text-sm font-medium text-slate-700">{message}</p>
    </div>
  );
}

export function ErrorBanner({ title = "Unable to load data", message, onRetry }) {
  return (
    <div
      className="rounded-2xl border border-rose-200 bg-rose-50 p-4 text-rose-900 shadow-sm"
      role="alert"
    >
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-3">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" aria-hidden="true" />
          <div>
            <h3 className="text-sm font-semibold">{title}</h3>
            <p className="mt-1 text-sm text-rose-800">{message}</p>
          </div>
        </div>
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="inline-flex items-center gap-1.5 self-start rounded-xl border border-rose-300 bg-white px-3 py-1.5 text-xs font-semibold text-rose-800 transition hover:bg-rose-100"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Retry
          </button>
        )}
      </div>
    </div>
  );
}

export function EmptyState({ icon: Icon = Inbox, title, description, action }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-moss-200 bg-white/80 p-8 text-center">
      <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-moss-100 text-canopy-700">
        <Icon className="h-6 w-6" aria-hidden="true" />
      </div>
      <h3 className="mt-3 text-sm font-semibold text-slate-900">{title}</h3>
      {description && <p className="mt-1 max-w-md text-xs text-slate-600">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function DisclaimerBanner({ title = "Data & Model Transparency", items = [], tone = "info" }) {
  if (!items || items.length === 0) return null;
  const styles =
    tone === "warning"
      ? "border-amber-200 bg-amber-50/90 text-amber-950"
      : "border-emerald-200 bg-emerald-50/80 text-canopy-900";
  const iconColor = tone === "warning" ? "text-amber-600" : "text-emerald-700";

  return (
    <div className={`rounded-2xl border p-3 text-xs sm:p-3.5 ${styles}`}>
      <div className="flex items-start gap-2.5">
        <Info className={`mt-0.5 h-4 w-4 shrink-0 ${iconColor}`} aria-hidden="true" />
        <div className="min-w-0">
          <p className="font-semibold">{title}</p>
          <ul className="mt-1 list-disc space-y-0.5 pl-4">
            {items.map((item, idx) => (
              <li key={idx}>{item}</li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}
