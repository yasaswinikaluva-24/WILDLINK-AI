import { ChevronLeft, ChevronRight } from "lucide-react";

export function Pagination({ total, limit, offset, onPageChange }) {
  const currentPage = Math.floor(offset / limit) + 1;
  const totalPages = Math.max(1, Math.ceil(total / limit));
  const start = total === 0 ? 0 : offset + 1;
  const end = Math.min(total, offset + limit);

  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-moss-200 bg-white px-4 py-3 text-xs text-slate-600">
      <span>
        Showing <strong className="font-mono text-slate-900">{start}</strong>–
        <strong className="font-mono text-slate-900">{end}</strong> of{" "}
        <strong className="font-mono text-slate-900">{total}</strong> records
      </span>
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={() => onPageChange(Math.max(0, offset - limit))}
          disabled={offset === 0}
          className="inline-flex items-center gap-1 rounded-lg border border-moss-200 bg-white px-2.5 py-1.5 font-medium text-slate-700 transition hover:bg-moss-50 disabled:cursor-not-allowed disabled:opacity-40"
        >
          <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
          Previous
        </button>
        <span className="font-mono text-slate-700">
          Page {currentPage} / {totalPages}
        </span>
        <button
          type="button"
          onClick={() => onPageChange(offset + limit)}
          disabled={offset + limit >= total}
          className="inline-flex items-center gap-1 rounded-lg border border-moss-200 bg-white px-2.5 py-1.5 font-medium text-slate-700 transition hover:bg-moss-50 disabled:cursor-not-allowed disabled:opacity-40"
        >
          Next
          <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}
