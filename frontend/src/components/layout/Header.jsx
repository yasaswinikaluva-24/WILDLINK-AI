import { Database, Menu, RefreshCw } from "lucide-react";

export function Header({ title, subtitle, health, onOpenMenu, onRefresh, refreshing }) {
  const isHealthy = health?.status === "ok" && health?.database === "connected";

  return (
    <header className="sticky top-0 z-20 border-b border-moss-200 bg-white/95 px-3 py-3 backdrop-blur-md sm:px-5 lg:px-6">
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex min-w-0 items-center gap-2.5">
          <button
            type="button"
            onClick={onOpenMenu}
            className="rounded-xl border border-moss-200 bg-white p-2 text-slate-700 hover:bg-moss-50 lg:hidden"
            aria-label="Open navigation menu"
          >
            <Menu className="h-5 w-5" />
          </button>
          <div>
            <h1 className="text-lg font-bold tracking-tight text-slate-900 sm:text-xl">
              {title}
            </h1>
            {subtitle && <p className="text-xs text-slate-500">{subtitle}</p>}
          </div>
        </div>

        <div className="flex items-center gap-2.5">
          <div
            className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium ${
              isHealthy
                ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                : "border-amber-200 bg-amber-50 text-amber-800"
            }`}
            title={
              health
                ? `${health.app_name} v${health.version} (${health.database})`
                : "Backend status pending or unreachable"
            }
          >
            <span
              className={`h-2 w-2 rounded-full ${
                isHealthy ? "bg-emerald-500" : "bg-amber-500"
              }`}
              aria-hidden="true"
            />
            <Database className="h-3.5 w-3.5" aria-hidden="true" />
            <span>{isHealthy ? "API & SQLite Connected" : "API Offline / Checking"}</span>
          </div>

          {onRefresh && (
            <button
              type="button"
              onClick={onRefresh}
              disabled={refreshing}
              className="inline-flex items-center gap-1.5 rounded-xl border border-moss-200 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-moss-50 disabled:opacity-50"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`}
                aria-hidden="true"
              />
              Refresh
            </button>
          )}
        </div>
      </div>
    </header>
  );
}
