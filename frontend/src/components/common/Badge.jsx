import {
  INCIDENT_STATUS_META,
  INCIDENT_TYPE_META,
  getRiskStyle,
  normalizeRiskCategory,
} from "../../utils/formatters";

export function Badge({ children, className = "" }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium whitespace-nowrap ${className}`}
    >
      {children}
    </span>
  );
}

export function RiskBadge({ level }) {
  const category = normalizeRiskCategory(level);
  const style = getRiskStyle(category);
  return (
    <Badge className={style.badge}>
      <span className={`h-1.5 w-1.5 rounded-full ${style.dot}`} aria-hidden="true" />
      {category}
    </Badge>
  );
}

export function IncidentStatusBadge({ status }) {
  const meta = INCIDENT_STATUS_META[status] || {
    label: status || "Unknown",
    badge: "bg-slate-100 text-slate-700 border-slate-200",
  };
  return <Badge className={meta.badge}>{meta.label}</Badge>;
}

export function IncidentTypeBadge({ type }) {
  const meta = INCIDENT_TYPE_META[type] || {
    label: type || "Unknown",
    badge: "bg-slate-100 text-slate-700 border-slate-200",
  };
  return <Badge className={meta.badge}>{meta.label}</Badge>;
}

export function DataProvenanceBadge({ isSynthetic, label }) {
  if (isSynthetic) {
    return (
      <Badge className="bg-violet-50 text-violet-800 border-violet-200">
        {label || "SYNTHETIC DEV DATA"}
      </Badge>
    );
  }
  return (
    <Badge className="bg-emerald-50 text-emerald-800 border-emerald-200">
      {label || "FIELD / UPLOAD DATA"}
    </Badge>
  );
}
