/** Consistent color scales, labels, and formatting helpers for WILDLINK AI. */

export const RISK_CATEGORY_STYLES = {
  Low: {
    hex: "#059669",
    badge: "bg-emerald-50 text-emerald-800 border-emerald-200",
    dot: "bg-emerald-500",
  },
  Moderate: {
    hex: "#D97706",
    badge: "bg-amber-50 text-amber-800 border-amber-200",
    dot: "bg-amber-500",
  },
  High: {
    hex: "#EA580C",
    badge: "bg-orange-50 text-orange-800 border-orange-200",
    dot: "bg-orange-500",
  },
  Critical: {
    hex: "#DC2626",
    badge: "bg-rose-50 text-rose-800 border-rose-200",
    dot: "bg-rose-600",
  },
};

export function normalizeRiskCategory(raw) {
  if (!raw) return "Moderate";
  const lower = String(raw).toLowerCase();
  if (lower === "low") return "Low";
  if (lower === "medium" || lower === "moderate") return "Moderate";
  if (lower === "high") return "High";
  if (lower === "critical") return "Critical";
  return "Moderate";
}

export function getRiskStyle(categoryOrLevel) {
  const normalized = normalizeRiskCategory(categoryOrLevel);
  return RISK_CATEGORY_STYLES[normalized] || RISK_CATEGORY_STYLES.Moderate;
}

export const INCIDENT_TYPE_META = {
  confirmed_collision: {
    label: "Confirmed Collision",
    badge: "bg-rose-50 text-rose-800 border-rose-200",
    color: "#DC2626",
  },
  wildlife_sighting: {
    label: "Wildlife Sighting",
    badge: "bg-emerald-50 text-emerald-800 border-emerald-200",
    color: "#059669",
  },
  roadside_detection: {
    label: "Roadside Detection",
    badge: "bg-teal-50 text-teal-800 border-teal-200",
    color: "#0D9488",
  },
  unverified_community_report: {
    label: "Unverified Community Report",
    badge: "bg-amber-50 text-amber-800 border-amber-200",
    color: "#D97706",
  },
};

export const INCIDENT_STATUS_META = {
  submitted: {
    label: "Submitted",
    badge: "bg-slate-100 text-slate-700 border-slate-300",
  },
  under_review: {
    label: "Under Review",
    badge: "bg-amber-50 text-amber-800 border-amber-200",
  },
  verified: {
    label: "Verified",
    badge: "bg-emerald-50 text-emerald-800 border-emerald-200",
  },
  rejected: {
    label: "Rejected",
    badge: "bg-rose-50 text-rose-800 border-rose-200",
  },
};

export const ALLOWED_REVIEW_TRANSITIONS = {
  submitted: ["under_review", "verified", "rejected"],
  under_review: ["under_review", "verified", "rejected"],
  verified: ["under_review", "rejected"],
  rejected: ["under_review"],
};

export function formatSpeciesName(species) {
  if (!species) return "Unknown";
  return String(species)
    .replace(/_/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

export function formatDateTime(isoString) {
  if (!isoString) return "—";
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) return String(isoString);
  return parsed.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatPercent(score) {
  if (score === null || score === undefined || Number.isNaN(Number(score))) {
    return "—";
  }
  return `${Math.round(Number(score) * 100)}%`;
}
