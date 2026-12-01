import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  CheckCircle2,
  ClipboardCheck,
  MapPin,
  Play,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
} from "lucide-react";

import { wildlinkApi } from "../api/client";
import { Badge, DataProvenanceBadge, RiskBadge } from "../components/common/Badge";
import {
  EMPTY_GLOBAL_FILTERS,
  GlobalFilterBar,
  toGlobalApiParams,
} from "../components/common/GlobalFilterBar";
import { Pagination } from "../components/common/Pagination";
import { StatCard } from "../components/common/StatCard";
import {
  DisclaimerBanner,
  EmptyState,
  ErrorBanner,
  LoadingState,
} from "../components/common/StateNotice";
import { formatDateTime, formatPercent, formatSpeciesName } from "../utils/formatters";

const PAGE_SIZE = 10;

const EVIDENCE_TIER_META = {
  verified_historical: {
    label: "Verified Historical Evidence",
    badge: "bg-emerald-50 text-emerald-800 border-emerald-200",
  },
  mixed_verified_and_model: {
    label: "Verified + Model Evidence",
    badge: "bg-teal-50 text-teal-800 border-teal-200",
  },
  unverified_reports_only: {
    label: "Unverified Reports Only",
    badge: "bg-amber-50 text-amber-800 border-amber-200",
  },
  synthetic_or_model_only: {
    label: "Synthetic / Model Basis Only",
    badge: "bg-violet-50 text-violet-800 border-violet-200",
  },
  insufficient_evidence: {
    label: "Insufficient Evidence",
    badge: "bg-slate-100 text-slate-700 border-slate-300",
  },
};

const RECOMMENDATION_STATUS_META = {
  proposed: "bg-slate-100 text-slate-700 border-slate-300",
  under_review: "bg-amber-50 text-amber-800 border-amber-200",
  approved: "bg-emerald-50 text-emerald-800 border-emerald-200",
  implemented: "bg-teal-50 text-teal-800 border-teal-200",
  dismissed: "bg-rose-50 text-rose-800 border-rose-200",
};

const ALLOWED_STATUS_TRANSITIONS = {
  proposed: ["under_review", "approved", "dismissed"],
  under_review: ["approved", "dismissed", "proposed"],
  approved: ["implemented", "under_review", "dismissed"],
  implemented: ["under_review"],
  dismissed: ["under_review"],
};

export function PreventionPage({ onHealthUpdate, registerRefresh }) {
  const [roadSegments, setRoadSegments] = useState([]);
  const [summary, setSummary] = useState(null);
  const [listData, setListData] = useState({ total: 0, limit: PAGE_SIZE, offset: 0, items: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  // Analysis runner state
  const [analyzeSegmentId, setAnalyzeSegmentId] = useState("");
  const [analyzing, setAnalyzing] = useState(false);
  const [analyzeFeedback, setAnalyzeFeedback] = useState(null);

  // Filters & pagination
  const [segmentFilter, setSegmentFilter] = useState("");
  const [priorityFilter, setPriorityFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [includeSyntheticOnly, setIncludeSyntheticOnly] = useState(true);
  const [searchQuery, setSearchQuery] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [globalFilters, setGlobalFilters] = useState({ ...EMPTY_GLOBAL_FILTERS });
  const [offset, setOffset] = useState(0);

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearch(searchQuery.trim());
    }, 250);
    return () => clearTimeout(timer);
  }, [searchQuery]);

  // Selected detail + human review state
  const [selectedRec, setSelectedRec] = useState(null);
  const [reviewForm, setReviewForm] = useState({
    status: "under_review",
    reviewed_by: "",
    review_notes: "",
  });
  const [updatingStatus, setUpdatingStatus] = useState(false);
  const [statusFeedback, setStatusFeedback] = useState(null);

  const loadPreventionData = useCallback(async (signal) => {
    setLoading(true);
    setError(null);
    const scopeParams = toGlobalApiParams(globalFilters);
    try {
      const [health, segs, sumResp, recResp] = await Promise.all([
        wildlinkApi.getHealth(signal),
        wildlinkApi.getRoadSegments(scopeParams, signal),
        wildlinkApi.getPreventionSummary(
          {
            include_synthetic_only: includeSyntheticOnly,
            continent_code: scopeParams.continent_code,
            country_code: scopeParams.country_code,
            admin_region: scopeParams.admin_region,
          },
          signal
        ),
        wildlinkApi.getPreventionRecommendations(
          {
            limit: PAGE_SIZE,
            offset,
            road_segment_id: segmentFilter || undefined,
            priority: priorityFilter || undefined,
            category: categoryFilter || undefined,
            status: statusFilter || undefined,
            include_synthetic_only: includeSyntheticOnly,
            search: debouncedSearch || undefined,
            continent_code: scopeParams.continent_code,
            country_code: scopeParams.country_code,
            admin_region: scopeParams.admin_region,
            park_name: scopeParams.park_name,
          },
          signal
        ),
      ]);
      onHealthUpdate?.(health);
      setRoadSegments(segs || []);
      setAnalyzeSegmentId((prev) => prev || (segs?.[0]?.id ? String(segs[0].id) : ""));
      setSummary(sumResp);
      setListData(recResp || { total: 0, limit: PAGE_SIZE, offset: 0, items: [] });
      setLoading(false);
    } catch (err) {
      if (err?.details?.name === "AbortError") return;
      onHealthUpdate?.(null);
      setError(err?.message || "Failed to load prevention intelligence data.");
      setLoading(false);
    }
  }, [
    offset,
    segmentFilter,
    priorityFilter,
    categoryFilter,
    statusFilter,
    includeSyntheticOnly,
    debouncedSearch,
    globalFilters,
    onHealthUpdate,
  ]);

  useEffect(() => {
    const controller = new AbortController();
    loadPreventionData(controller.signal);
    return () => controller.abort();
  }, [loadPreventionData]);

  useEffect(() => {
    registerRefresh?.(loadPreventionData);
  }, [registerRefresh, loadPreventionData]);

  const selectRecommendation = (rec) => {
    setSelectedRec(rec);
    setStatusFeedback(null);
    const transitions = ALLOWED_STATUS_TRANSITIONS[rec.status] || [];
    setReviewForm({
      status: transitions[0] || "under_review",
      reviewed_by: "",
      review_notes: "",
    });
  };

  const handleAnalyzeSegment = async () => {
    if (!analyzeSegmentId) return;
    setAnalyzing(true);
    setAnalyzeFeedback(null);
    try {
      const resp = await wildlinkApi.analyzePreventionForSegment(Number(analyzeSegmentId));
      setAnalyzeFeedback({
        type: "success",
        text: `Analyzed ${resp.road_segment_code}: ${resp.created_count} created, ${resp.updated_count} updated, ${resp.skipped_dismissed_count} dismissed preserved (evidence tier: ${resp.evidence_summary.evidence_tier}).`,
      });
      setOffset(0);
      await loadPreventionData();
      if (resp.recommendations?.length > 0) {
        selectRecommendation(resp.recommendations[0]);
      }
    } catch (err) {
      setAnalyzeFeedback({
        type: "error",
        text: err?.message || "Failed to run corridor prevention analysis.",
      });
    } finally {
      setAnalyzing(false);
    }
  };

  const handleStatusUpdate = async (e) => {
    e.preventDefault();
    if (!selectedRec) return;
    setUpdatingStatus(true);
    setStatusFeedback(null);
    try {
      const updated = await wildlinkApi.updatePreventionStatus(selectedRec.id, {
        status: reviewForm.status,
        reviewed_by: reviewForm.reviewed_by.trim(),
        review_notes: reviewForm.review_notes.trim() || null,
      });
      setStatusFeedback({
        type: "success",
        text: `Recommendation #${updated.id} updated to '${updated.status}'.`,
      });
      await loadPreventionData();
      selectRecommendation(updated);
    } catch (err) {
      setStatusFeedback({
        type: "error",
        text: err?.message || "Failed to update recommendation status.",
      });
    } finally {
      setUpdatingStatus(false);
    }
  };

  const categoryOptions = useMemo(() => {
    const keys = Object.keys(summary?.category_breakdown || {});
    return keys.sort();
  }, [summary]);

  const priorityCounts = summary?.priority_breakdown || {};
  const highCriticalCount = (priorityCounts.High ?? 0) + (priorityCounts.Critical ?? 0);
  const allowedNextStatuses = selectedRec
    ? ALLOWED_STATUS_TRANSITIONS[selectedRec.status] || []
    : [];

  if (loading && !summary) {
    return <LoadingState message="Loading prevention intelligence and corridor assessments..." />;
  }

  if (error && !summary) {
    return (
      <ErrorBanner
        title="Prevention Intelligence Unavailable"
        message={error}
        onRetry={loadPreventionData}
      />
    );
  }

  return (
    <div className="space-y-6">
      <DisclaimerBanner
        title="Decision-Support & Evidence Guardrails"
        items={
          summary?.limitations || [
            "Recommendations are evidence-informed assessments requiring human engineering and ecological review.",
            "No intervention is claimed to guarantee elimination of wildlife-vehicle collisions.",
            "Interventions effective in one country or biome do not automatically suit all regions globally without local engineering and ecological evaluation.",
          ]
        }
      />

      <GlobalFilterBar
        filters={globalFilters}
        onChange={(next) => {
          setGlobalFilters(next);
          setOffset(0);
        }}
        onReset={() => {
          setGlobalFilters({ ...EMPTY_GLOBAL_FILTERS });
          setOffset(0);
        }}
        showSpecies={false}
        showDates={false}
        title="Global Jurisdiction & Corridor Prevention Filters"
      />

      {error && (
        <ErrorBanner title="Refresh Warning" message={error} onRetry={loadPreventionData} />
      )}

      {/* KPI Cards */}
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          title="Total Recommendations"
          value={summary?.total_recommendations ?? 0}
          subtitle={`Across ${summary?.segments_with_recommendations ?? 0} analyzed corridor(s)`}
          icon={ShieldCheck}
          accent="emerald"
        />
        <StatCard
          title="High & Critical Priority"
          value={highCriticalCount}
          subtitle={`${priorityCounts.Critical ?? 0} Critical · ${priorityCounts.High ?? 0} High`}
          icon={ShieldAlert}
          accent="rose"
        />
        <StatCard
          title="Verified Evidence Backed"
          value={summary?.verified_evidence_backed_count ?? 0}
          subtitle={`${summary?.synthetic_or_model_only_count ?? 0} synthetic/model only · ${
            summary?.unverified_only_count ?? 0
          } unverified only`}
          icon={CheckCircle2}
          accent="emerald"
        />
        <StatCard
          title="Pending Human Review"
          value={summary?.pending_human_review_count ?? 0}
          subtitle={`${summary?.status_breakdown?.approved ?? 0} approved · ${
            summary?.status_breakdown?.implemented ?? 0
          } implemented`}
          icon={ClipboardCheck}
          accent="amber"
        />
      </section>

      {/* Priority Distribution & Corridor Analyzer */}
      <section className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="rounded-2xl border border-moss-200 bg-white p-5 shadow-sm lg:col-span-6">
          <h2 className="text-base font-semibold text-slate-900">
            Priority Distribution
          </h2>
          <p className="text-xs text-slate-500">
            Live database counts across persisted assessments
          </p>
          <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
            {["Critical", "High", "Moderate", "Low"].map((lvl) => (
              <div
                key={lvl}
                className="rounded-xl border border-moss-200 bg-moss-50/70 p-3 text-center"
              >
                <RiskBadge level={lvl} />
                <p className="mt-2 font-mono text-2xl font-bold text-slate-900">
                  {priorityCounts[lvl] ?? 0}
                </p>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-2xl border border-moss-200 bg-white p-5 shadow-sm lg:col-span-6">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-emerald-700" aria-hidden="true" />
            <h2 className="text-base font-semibold text-slate-900">
              Run Corridor Prevention Analysis
            </h2>
          </div>
          <p className="mt-0.5 text-xs text-slate-500">
            Evaluates segment risk, verified collisions, detections, and hotspots without
            creating duplicate rows
          </p>

          <div className="mt-4 flex flex-col gap-3 sm:flex-row">
            <select
              aria-label="Select road segment to analyze"
              value={analyzeSegmentId}
              onChange={(e) => setAnalyzeSegmentId(e.target.value)}
              className="flex-1 rounded-xl border border-moss-200 bg-moss-50 px-3 py-2 text-xs font-medium text-slate-800 focus:border-emerald-500 focus:outline-none"
            >
              {roadSegments.map((seg) => (
                <option key={seg.id} value={seg.id}>
                  {seg.code} — {seg.name}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={analyzing || !analyzeSegmentId}
              onClick={handleAnalyzeSegment}
              className="inline-flex items-center justify-center gap-2 rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-emerald-700 disabled:opacity-60"
            >
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
              {analyzing ? "Analyzing..." : "Analyze Corridor"}
            </button>
          </div>

          {analyzeFeedback && (
            <div
              className={`mt-3 rounded-xl border p-3 text-xs ${
                analyzeFeedback.type === "error"
                  ? "border-rose-200 bg-rose-50 text-rose-900"
                  : "border-emerald-200 bg-emerald-50 text-emerald-900"
              }`}
              role="status"
            >
              {analyzeFeedback.text}
            </div>
          )}
        </div>
      </section>

      {/* Filters */}
      <section className="rounded-2xl border border-moss-200 bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-center gap-2.5 text-xs">
          <div className="relative min-w-[200px] flex-1 sm:max-w-xs">
            <Search
              className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-slate-400"
              aria-hidden="true"
            />
            <input
              type="text"
              placeholder="Search recommendation title or reason..."
              value={searchQuery}
              onChange={(e) => {
                setSearchQuery(e.target.value);
                setOffset(0);
              }}
              className="w-full rounded-xl border border-moss-200 bg-moss-50 py-1.5 pl-8 pr-3 text-xs focus:border-emerald-500 focus:outline-none"
            />
          </div>

          <select
            aria-label="Filter by road segment"
            value={segmentFilter}
            onChange={(e) => {
              setSegmentFilter(e.target.value);
              setOffset(0);
            }}
            className="rounded-xl border border-moss-200 bg-moss-50 px-3 py-1.5"
          >
            <option value="">All Segments</option>
            {roadSegments.map((s) => (
              <option key={s.id} value={s.id}>
                {s.code}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by priority"
            value={priorityFilter}
            onChange={(e) => {
              setPriorityFilter(e.target.value);
              setOffset(0);
            }}
            className="rounded-xl border border-moss-200 bg-moss-50 px-3 py-1.5"
          >
            <option value="">All Priorities</option>
            <option value="Critical">Critical</option>
            <option value="High">High</option>
            <option value="Moderate">Moderate</option>
            <option value="Low">Low</option>
          </select>

          <select
            aria-label="Filter by category"
            value={categoryFilter}
            onChange={(e) => {
              setCategoryFilter(e.target.value);
              setOffset(0);
            }}
            className="rounded-xl border border-moss-200 bg-moss-50 px-3 py-1.5"
          >
            <option value="">All Categories</option>
            {categoryOptions.map((cat) => (
              <option key={cat} value={cat}>
                {cat.replace(/_/g, " ")}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setOffset(0);
            }}
            className="rounded-xl border border-moss-200 bg-moss-50 px-3 py-1.5"
          >
            <option value="">All Statuses</option>
            <option value="proposed">Proposed</option>
            <option value="under_review">Under Review</option>
            <option value="approved">Approved</option>
            <option value="implemented">Implemented</option>
            <option value="dismissed">Dismissed</option>
          </select>

          <label className="ml-auto inline-flex cursor-pointer items-center gap-1.5 font-medium text-slate-700">
            <input
              type="checkbox"
              checked={includeSyntheticOnly}
              onChange={(e) => {
                setIncludeSyntheticOnly(e.target.checked);
                setOffset(0);
              }}
              className="rounded border-moss-200 text-emerald-600 focus:ring-emerald-500"
            />
            Include synthetic/model-only basis
          </label>
        </div>
      </section>

      {/* Recommendations List + Detail Panel */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="overflow-hidden rounded-2xl border border-moss-200 bg-white shadow-sm lg:col-span-7">
          {listData.items.length === 0 ? (
            <div className="p-8">
              <EmptyState
                icon={ShieldCheck}
                title="No prevention recommendations match current filters"
                description="Select a road segment above and click 'Analyze Corridor' to generate evidence-based assessments."
              />
            </div>
          ) : (
            <>
              <div className="divide-y divide-moss-100">
                {listData.items.map((rec) => {
                  const tierMeta =
                    EVIDENCE_TIER_META[rec.evidence_tier] ||
                    EVIDENCE_TIER_META.insufficient_evidence;
                  const statusCls =
                    RECOMMENDATION_STATUS_META[rec.status] ||
                    RECOMMENDATION_STATUS_META.proposed;
                  const isSelected = selectedRec?.id === rec.id;
                  return (
                    <button
                      key={rec.id}
                      type="button"
                      onClick={() => selectRecommendation(rec)}
                      className={`block w-full p-4 text-left transition ${
                        isSelected ? "bg-emerald-50/70" : "hover:bg-moss-50/70"
                      }`}
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div>
                          <span className="font-mono text-[11px] font-semibold text-emerald-800">
                            #{rec.id} · {rec.road_segment_code || `Segment #${rec.road_segment_id}`}
                          </span>
                          <h3 className="mt-0.5 text-sm font-semibold text-slate-900">
                            {rec.title}
                          </h3>
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <RiskBadge level={rec.priority} />
                          <Badge className={statusCls}>{rec.status.replace("_", " ")}</Badge>
                        </div>
                      </div>
                      <p className="mt-1.5 text-xs text-slate-600">{rec.reason}</p>
                      <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                        <Badge className={tierMeta.badge}>{tierMeta.label}</Badge>
                        {rec.requires_human_review && (
                          <Badge className="border-slate-200 bg-white text-slate-700">
                            Human Review Required
                          </Badge>
                        )}
                        <DataProvenanceBadge
                          isSynthetic={rec.is_synthetic_basis}
                          label={rec.is_synthetic_basis ? "SYNTHETIC / MODEL BASIS" : "VERIFIED EVIDENCE"}
                        />
                      </div>
                    </button>
                  );
                })}
              </div>
              <Pagination
                total={listData.total}
                limit={listData.limit}
                offset={listData.offset}
                onPageChange={(nextOffset) => setOffset(nextOffset)}
              />
            </>
          )}
        </div>

        {/* Detail & Status Review Panel */}
        <div className="rounded-2xl border border-moss-200 bg-white p-5 shadow-sm lg:col-span-5">
          {!selectedRec ? (
            <EmptyState
              icon={ClipboardCheck}
              title="Select a recommendation to inspect evidence"
              description="View supporting incidents, risk model context, limitations, and update human review status."
            />
          ) : (
            <div className="space-y-4 text-xs">
              <div className="flex flex-wrap items-start justify-between gap-2 border-b border-moss-100 pb-3">
                <div>
                  <span className="font-mono text-xs font-semibold text-emerald-800">
                    Recommendation #{selectedRec.id} ·{" "}
                    {selectedRec.road_segment_code || `Segment #${selectedRec.road_segment_id}`}
                  </span>
                  <h3 className="mt-1 text-sm font-bold text-slate-900">
                    {selectedRec.title}
                  </h3>
                </div>
                <Link
                  to={`/map?segment=${selectedRec.road_segment_id}`}
                  className="inline-flex items-center gap-1 rounded-lg border border-moss-200 bg-moss-50 px-2.5 py-1 font-semibold text-emerald-800 hover:bg-moss-100"
                >
                  <MapPin className="h-3 w-3" aria-hidden="true" />
                  View on Map
                </Link>
              </div>

              <p className="leading-relaxed text-slate-700">{selectedRec.description}</p>

              <div className="rounded-xl border border-moss-200 bg-moss-50/70 p-3.5 space-y-2">
                <p className="font-semibold text-slate-900">Evidence &amp; Rationale</p>
                <p className="text-slate-700">{selectedRec.reason}</p>
                <div className="grid grid-cols-2 gap-2 pt-1 font-mono text-[11px] text-slate-700">
                  <div>
                    Verified Collisions:{" "}
                    <strong>{selectedRec.supporting_evidence?.verified_real_collisions ?? 0}</strong>
                  </div>
                  <div>
                    Verified Sightings:{" "}
                    <strong>{selectedRec.supporting_evidence?.verified_real_sightings ?? 0}</strong>
                  </div>
                  <div>
                    Real Detections:{" "}
                    <strong>{selectedRec.supporting_evidence?.real_detections ?? 0}</strong>
                  </div>
                  <div>
                    Pending Reports:{" "}
                    <strong>{selectedRec.supporting_evidence?.unverified_reports ?? 0}</strong>
                  </div>
                  <div>
                    Risk Score:{" "}
                    <strong>
                      {selectedRec.supporting_evidence?.latest_risk_score != null
                        ? formatPercent(selectedRec.supporting_evidence.latest_risk_score)
                        : "None"}
                    </strong>
                  </div>
                  <div>
                    Analysis Runs: <strong>{selectedRec.analysis_runs}</strong>
                  </div>
                </div>
                {selectedRec.supporting_evidence?.observed_species?.length > 0 && (
                  <p className="text-[11px] text-slate-600">
                    Species:{" "}
                    {selectedRec.supporting_evidence.observed_species
                      .map((sp) => formatSpeciesName(sp))
                      .join(", ")}
                  </p>
                )}
              </div>

              <div className="rounded-xl border border-emerald-200 bg-emerald-50/70 p-3.5">
                <p className="font-semibold text-canopy-900">Suggested Next Action</p>
                <p className="mt-1 text-canopy-900/90">
                  {selectedRec.suggested_next_action}
                </p>
              </div>

              <div className="rounded-xl border border-amber-200 bg-amber-50/80 p-3.5 text-amber-950">
                <p className="font-semibold">Limitations &amp; Caveats</p>
                <ul className="mt-1 list-disc space-y-1 pl-4">
                  {(selectedRec.limitations || []).map((lim, idx) => (
                    <li key={idx}>{lim}</li>
                  ))}
                </ul>
              </div>

              <p className="text-[11px] text-slate-500">
                Last analyzed: {formatDateTime(selectedRec.last_analyzed_at)}
                {selectedRec.reviewed_by
                  ? ` · Reviewed by ${selectedRec.reviewed_by} (${formatDateTime(selectedRec.reviewed_at)})`
                  : ""}
              </p>

              {/* Human Review Form */}
              <form
                onSubmit={handleStatusUpdate}
                className="space-y-3 border-t border-moss-200 pt-4"
              >
                <h4 className="text-sm font-semibold text-slate-900">
                  Human Review Status Update
                </h4>
                {statusFeedback && (
                  <div
                    className={`rounded-xl border p-2.5 ${
                      statusFeedback.type === "error"
                        ? "border-rose-200 bg-rose-50 text-rose-900"
                        : "border-emerald-200 bg-emerald-50 text-emerald-900"
                    }`}
                  >
                    {statusFeedback.text}
                  </div>
                )}
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                  <label className="block">
                    <span className="font-medium text-slate-700">New Status</span>
                    <select
                      value={reviewForm.status}
                      onChange={(e) =>
                        setReviewForm((p) => ({ ...p, status: e.target.value }))
                      }
                      className="mt-1 w-full rounded-xl border border-moss-200 px-3 py-2"
                    >
                      {allowedNextStatuses.map((st) => (
                        <option key={st} value={st}>
                          {st}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="block">
                    <span className="font-medium text-slate-700">Reviewer Name *</span>
                    <input
                      type="text"
                      required
                      minLength={2}
                      placeholder="e.g. Wildlife Engineer"
                      value={reviewForm.reviewed_by}
                      onChange={(e) =>
                        setReviewForm((p) => ({ ...p, reviewed_by: e.target.value }))
                      }
                      className="mt-1 w-full rounded-xl border border-moss-200 px-3 py-2"
                    />
                  </label>
                </div>
                <label className="block">
                  <span className="font-medium text-slate-700">Review Notes</span>
                  <input
                    type="text"
                    placeholder="Feasibility rationale or field verification note"
                    value={reviewForm.review_notes}
                    onChange={(e) =>
                      setReviewForm((p) => ({ ...p, review_notes: e.target.value }))
                    }
                    className="mt-1 w-full rounded-xl border border-moss-200 px-3 py-2"
                  />
                </label>
                <button
                  type="submit"
                  disabled={updatingStatus || allowedNextStatuses.length === 0}
                  className="w-full rounded-xl bg-canopy-900 px-4 py-2.5 font-semibold text-white transition hover:bg-canopy-800 disabled:opacity-50"
                >
                  {updatingStatus ? "Updating..." : "Update Recommendation Status"}
                </button>
              </form>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
