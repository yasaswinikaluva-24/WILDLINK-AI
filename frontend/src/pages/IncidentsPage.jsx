import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  Copy,
  Edit3,
  Plus,
  Search,
  X,
} from "lucide-react";

import { wildlinkApi } from "../api/client";
import {
  DataProvenanceBadge,
  IncidentStatusBadge,
  IncidentTypeBadge,
  RiskBadge,
} from "../components/common/Badge";
import {
  EMPTY_GLOBAL_FILTERS,
  GlobalFilterBar,
  toGlobalApiParams,
} from "../components/common/GlobalFilterBar";
import { Pagination } from "../components/common/Pagination";
import {
  DisclaimerBanner,
  EmptyState,
  ErrorBanner,
  LoadingState,
} from "../components/common/StateNotice";
import {
  ALLOWED_REVIEW_TRANSITIONS,
  formatDateTime,
  formatPercent,
  formatSpeciesName,
} from "../utils/formatters";

const PAGE_SIZE = 10;

function toLocalInputDefault() {
  const now = new Date();
  now.setMinutes(now.getMinutes() - now.getTimezoneOffset());
  return now.toISOString().slice(0, 16);
}

export function IncidentsPage({ onHealthUpdate, registerRefresh }) {
  const [roadSegments, setRoadSegments] = useState([]);
  const [incidentsData, setIncidentsData] = useState({ total: 0, limit: PAGE_SIZE, offset: 0, items: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  // Filters & search
  const [statusFilter, setStatusFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");
  const [segmentFilter, setSegmentFilter] = useState("");
  const [duplicateOnly, setDuplicateOnly] = useState("");
  const [includeSynthetic, setIncludeSynthetic] = useState(true);
  const [speciesSearch, setSpeciesSearch] = useState("");
  const [debouncedSpecies, setDebouncedSpecies] = useState("");
  const [globalFilters, setGlobalFilters] = useState({ ...EMPTY_GLOBAL_FILTERS });
  const [offset, setOffset] = useState(0);

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSpecies(speciesSearch.trim());
    }, 250);
    return () => clearTimeout(timer);
  }, [speciesSearch]);

  // Submission drawer
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [createForm, setCreateForm] = useState({
    species: "",
    incident_at: toLocalInputDefault(),
    latitude: "",
    longitude: "",
    road_segment_id: "",
    incident_type: "wildlife_sighting",
    animal_count: "1",
    country_code: "",
    admin_region: "",
    district_name: "",
    park_name: "",
    provenance_url: "",
    description: "",
    evidence_references: "",
    reporter_name: "",
    reporter_role: "community",
  });
  const [submitting, setSubmitting] = useState(false);
  const [submitBanner, setSubmitBanner] = useState(null);

  // Selected incident detail / edit / review
  const [selectedIncident, setSelectedIncident] = useState(null);
  const [editMode, setEditMode] = useState(false);
  const [editForm, setEditForm] = useState({});
  const [reviewForm, setReviewForm] = useState({
    status: "under_review",
    reviewed_by: "",
    review_notes: "",
    clear_duplicate_flag: false,
  });
  const [actionLoading, setActionLoading] = useState(false);
  const [actionResult, setActionResult] = useState(null);
  const [actionError, setActionError] = useState(null);

  const loadIncidents = useCallback(async (signal) => {
    setLoading(true);
    setError(null);
    const scopeParams = toGlobalApiParams(globalFilters);
    try {
      const [health, segs, list] = await Promise.all([
        wildlinkApi.getHealth(signal),
        wildlinkApi.getRoadSegments(scopeParams, signal),
        wildlinkApi.getIncidents(
          {
            limit: PAGE_SIZE,
            offset,
            status: statusFilter || undefined,
            incident_type: typeFilter || undefined,
            road_segment_id: segmentFilter || undefined,
            species: debouncedSpecies || globalFilters.species || undefined,
            flagged_duplicate: duplicateOnly === "" ? undefined : duplicateOnly,
            include_synthetic: includeSynthetic,
            continent_code: scopeParams.continent_code,
            country_code: scopeParams.country_code,
            admin_region: scopeParams.admin_region,
            district_name: scopeParams.district_name,
            park_name: scopeParams.park_name,
            date_from: scopeParams.date_from,
            date_to: scopeParams.date_to,
          },
          signal
        ),
      ]);
      onHealthUpdate?.(health);
      setRoadSegments(segs || []);
      setIncidentsData(list || { total: 0, limit: PAGE_SIZE, offset: 0, items: [] });
      setLoading(false);
    } catch (err) {
      if (err?.details?.name === "AbortError") return;
      onHealthUpdate?.(null);
      setError(err?.message || "Failed to load wildlife incidents.");
      setLoading(false);
    }
  }, [
    offset,
    statusFilter,
    typeFilter,
    segmentFilter,
    debouncedSpecies,
    duplicateOnly,
    includeSynthetic,
    globalFilters,
    onHealthUpdate,
  ]);

  useEffect(() => {
    const controller = new AbortController();
    loadIncidents(controller.signal);
    return () => controller.abort();
  }, [loadIncidents]);

  useEffect(() => {
    registerRefresh?.(loadIncidents);
  }, [registerRefresh, loadIncidents]);

  const segmentNameMap = useMemo(() => {
    const map = new Map();
    roadSegments.forEach((s) => map.set(s.id, `${s.code} — ${s.name}`));
    return map;
  }, [roadSegments]);

  const selectIncident = (inc) => {
    setSelectedIncident(inc);
    setEditMode(false);
    setActionError(null);
    setActionResult(null);
    const transitions = ALLOWED_REVIEW_TRANSITIONS[inc.status] || [];
    setReviewForm({
      status: transitions[0] || "under_review",
      reviewed_by: "",
      review_notes: "",
      clear_duplicate_flag: false,
    });
    setEditForm({
      species: inc.species || "",
      animal_count: String(inc.animal_count || 1),
      description: inc.description || "",
      incident_type: inc.incident_type,
      road_segment_id: inc.road_segment_id ? String(inc.road_segment_id) : "",
    });
  };

  const handleUseSegmentMidpoint = () => {
    if (!createForm.road_segment_id) return;
    const seg = roadSegments.find((s) => String(s.id) === createForm.road_segment_id);
    if (!seg) return;
    const midLat = ((seg.start_lat + seg.end_lat) / 2).toFixed(5);
    const midLng = ((seg.start_lng + seg.end_lng) / 2).toFixed(5);
    setCreateForm((prev) => ({ ...prev, latitude: midLat, longitude: midLng }));
  };

  const handleCreateSubmit = async (e) => {
    e.preventDefault();
    setSubmitting(true);
    setSubmitBanner(null);

    try {
      const parsedDate = new Date(createForm.incident_at);
      if (Number.isNaN(parsedDate.getTime())) {
        throw new Error("Please enter a valid incident date and time.");
      }
      const lat = Number(createForm.latitude);
      const lng = Number(createForm.longitude);
      if (Number.isNaN(lat) || lat < -90 || lat > 90 || Number.isNaN(lng) || lng < -180 || lng > 180) {
        throw new Error("Latitude must be between -90 and 90, and longitude between -180 and 180.");
      }
      const isoDate = parsedDate.toISOString();
      const evidenceList = createForm.evidence_references
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);

      const payload = {
        species: createForm.species.trim() || "unknown",
        incident_at: isoDate,
        latitude: Number(createForm.latitude),
        longitude: Number(createForm.longitude),
        road_segment_id: createForm.road_segment_id
          ? Number(createForm.road_segment_id)
          : null,
        incident_type: createForm.incident_type,
        animal_count: Number(createForm.animal_count) || 1,
        country_code: createForm.country_code.trim() || null,
        admin_region: createForm.admin_region.trim() || null,
        district_name: createForm.district_name.trim() || null,
        park_name: createForm.park_name.trim() || null,
        provenance_url: createForm.provenance_url.trim() || null,
        description: createForm.description.trim() || null,
        evidence_references: evidenceList,
        reporter_name: createForm.reporter_name.trim() || null,
        reporter_role: createForm.reporter_role,
      };

      const resp = await wildlinkApi.createIncident(payload);
      setSubmitBanner({
        type: resp.duplicate_warning ? "warning" : "success",
        message: resp.message,
        duplicateWarning: resp.duplicate_warning,
      });
      setCreateForm({
        species: "",
        incident_at: toLocalInputDefault(),
        latitude: "",
        longitude: "",
        road_segment_id: "",
        incident_type: "wildlife_sighting",
        animal_count: "1",
        country_code: "",
        admin_region: "",
        district_name: "",
        park_name: "",
        provenance_url: "",
        description: "",
        evidence_references: "",
        reporter_name: "",
        reporter_role: "community",
      });
      setShowCreateForm(false);
      setOffset(0);
      await loadIncidents();
      selectIncident(resp.incident);
    } catch (err) {
      setSubmitBanner({
        type: "error",
        message: err?.message || "Unable to submit incident report.",
      });
    } finally {
      setSubmitting(false);
    }
  };

  const handleSaveEdit = async (e) => {
    e.preventDefault();
    if (!selectedIncident) return;
    setActionLoading(true);
    setActionError(null);
    setActionResult(null);
    try {
      const updated = await wildlinkApi.updateIncident(selectedIncident.id, {
        species: editForm.species.trim() || "unknown",
        animal_count: Number(editForm.animal_count) || 1,
        description: editForm.description.trim() || null,
        incident_type: editForm.incident_type,
        road_segment_id: editForm.road_segment_id ? Number(editForm.road_segment_id) : null,
      });
      setEditMode(false);
      await loadIncidents();
      selectIncident(updated);
      setActionResult({ note: "Incident details updated successfully." });
    } catch (err) {
      setActionError(err?.message || "Failed to update incident details.");
    } finally {
      setActionLoading(false);
    }
  };

  const handleReviewSubmit = async (e) => {
    e.preventDefault();
    if (!selectedIncident) return;
    setActionLoading(true);
    setActionError(null);
    setActionResult(null);
    try {
      const resp = await wildlinkApi.reviewIncident(selectedIncident.id, {
        status: reviewForm.status,
        reviewed_by: reviewForm.reviewed_by.trim(),
        review_notes: reviewForm.review_notes.trim() || null,
        clear_duplicate_flag: reviewForm.clear_duplicate_flag,
      });
      await loadIncidents();
      selectIncident(resp.incident);
      setActionResult({
        note: resp.risk_integration_note,
        riskUpdate: resp.risk_update,
      });
    } catch (err) {
      setActionError(err?.message || "Review submission failed.");
    } finally {
      setActionLoading(false);
    }
  };

  const allowedNextStatuses = selectedIncident
    ? ALLOWED_REVIEW_TRANSITIONS[selectedIncident.status] || []
    : [];

  return (
    <div className="space-y-6">
      <DisclaimerBanner
        title="Verification & Duplicate Safeguards"
        items={[
          "All manual and community reports always start with status 'submitted' and require explicit reviewer approval before affecting verified counts or risk estimates.",
          "Possible duplicates are flagged via configurable spatial/temporal distance rules for human review and are never automatically deleted.",
        ]}
      />

      {submitBanner && (
        <div
          className={`rounded-2xl border p-4 text-xs shadow-sm ${
            submitBanner.type === "error"
              ? "border-rose-200 bg-rose-50 text-rose-900"
              : submitBanner.type === "warning"
              ? "border-amber-200 bg-amber-50 text-amber-950"
              : "border-emerald-200 bg-emerald-50 text-emerald-950"
          }`}
          role="status"
        >
          <p className="font-semibold">{submitBanner.message}</p>
          {submitBanner.duplicateWarning && (
            <p className="mt-1 font-medium text-amber-800">
              Duplicate Flag: {submitBanner.duplicateWarning}
            </p>
          )}
        </div>
      )}

      {/* Global Cascading Filter Bar */}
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
        title="Global Geographic, Park & Date Filters"
      />

      {/* Action & Filter Header */}
      <section className="rounded-2xl border border-moss-200 bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-1 flex-wrap items-center gap-2.5">
            <div className="relative min-w-[200px] flex-1 sm:max-w-xs">
              <Search
                className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-slate-400"
                aria-hidden="true"
              />
              <input
                type="text"
                placeholder="Filter by species (e.g. elephant)..."
                value={speciesSearch}
                onChange={(e) => {
                  setSpeciesSearch(e.target.value);
                  setOffset(0);
                }}
                className="w-full rounded-xl border border-moss-200 bg-moss-50 py-1.5 pl-8 pr-3 text-xs text-slate-800 focus:border-emerald-500 focus:outline-none"
              />
            </div>

            <select
              aria-label="Filter by incident status"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setOffset(0);
              }}
              className="rounded-xl border border-moss-200 bg-moss-50 px-3 py-1.5 text-xs"
            >
              <option value="">All Statuses</option>
              <option value="submitted">Submitted</option>
              <option value="under_review">Under Review</option>
              <option value="verified">Verified</option>
              <option value="rejected">Rejected</option>
            </select>

            <select
              aria-label="Filter by incident type"
              value={typeFilter}
              onChange={(e) => {
                setTypeFilter(e.target.value);
                setOffset(0);
              }}
              className="rounded-xl border border-moss-200 bg-moss-50 px-3 py-1.5 text-xs"
            >
              <option value="">All Incident Types</option>
              <option value="confirmed_collision">Confirmed Collision</option>
              <option value="wildlife_sighting">Wildlife Sighting</option>
              <option value="roadside_detection">Roadside Detection</option>
              <option value="unverified_community_report">Unverified Community Report</option>
            </select>

            <select
              aria-label="Filter by road segment"
              value={segmentFilter}
              onChange={(e) => {
                setSegmentFilter(e.target.value);
                setOffset(0);
              }}
              className="rounded-xl border border-moss-200 bg-moss-50 px-3 py-1.5 text-xs"
            >
              <option value="">All Corridors</option>
              {roadSegments.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.code}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter by duplicate flag"
              value={duplicateOnly}
              onChange={(e) => {
                setDuplicateOnly(e.target.value);
                setOffset(0);
              }}
              className="rounded-xl border border-moss-200 bg-moss-50 px-3 py-1.5 text-xs"
            >
              <option value="">All Duplicate States</option>
              <option value="true">Flagged Duplicates Only</option>
              <option value="false">Non-Flagged Only</option>
            </select>

            <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs font-medium text-slate-700">
              <input
                type="checkbox"
                checked={includeSynthetic}
                onChange={(e) => {
                  setIncludeSynthetic(e.target.checked);
                  setOffset(0);
                }}
                className="rounded border-moss-200 text-emerald-600 focus:ring-emerald-500"
              />
              Include synthetic
            </label>
          </div>

          <button
            type="button"
            onClick={() => setShowCreateForm((prev) => !prev)}
            className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-emerald-700"
          >
            {showCreateForm ? (
              <>
                <X className="h-3.5 w-3.5" aria-hidden="true" />
                Close Form
              </>
            ) : (
              <>
                <Plus className="h-3.5 w-3.5" aria-hidden="true" />
                Report Incident
              </>
            )}
          </button>
        </div>

        {/* Manual Incident Submission Form */}
        {showCreateForm && (
          <form
            onSubmit={handleCreateSubmit}
            className="mt-4 space-y-4 border-t border-moss-200 pt-4 text-xs"
          >
            <h2 className="text-sm font-semibold text-slate-900">
              Submit Manual Wildlife Incident Report
            </h2>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <label className="block">
                <span className="font-medium text-slate-700">Incident Type *</span>
                <select
                  required
                  value={createForm.incident_type}
                  onChange={(e) =>
                    setCreateForm((p) => ({ ...p, incident_type: e.target.value }))
                  }
                  className="mt-1 w-full rounded-xl border border-moss-200 px-3 py-2"
                >
                  <option value="wildlife_sighting">Wildlife Sighting</option>
                  <option value="confirmed_collision">Confirmed Collision</option>
                  <option value="roadside_detection">Roadside Detection</option>
                  <option value="unverified_community_report">
                    Unverified Community Report
                  </option>
                </select>
              </label>

              <label className="block">
                <span className="font-medium text-slate-700">Species (if known)</span>
                <input
                  type="text"
                  placeholder="e.g. elephant, spotted_deer"
                  value={createForm.species}
                  onChange={(e) => setCreateForm((p) => ({ ...p, species: e.target.value }))}
                  className="mt-1 w-full rounded-xl border border-moss-200 px-3 py-2"
                />
              </label>

              <label className="block">
                <span className="font-medium text-slate-700">Animal Count *</span>
                <input
                  type="number"
                  min="1"
                  max="500"
                  required
                  value={createForm.animal_count}
                  onChange={(e) =>
                    setCreateForm((p) => ({ ...p, animal_count: e.target.value }))
                  }
                  className="mt-1 w-full rounded-xl border border-moss-200 px-3 py-2"
                />
              </label>

              <label className="block">
                <span className="font-medium text-slate-700">Incident Date &amp; Time *</span>
                <input
                  type="datetime-local"
                  required
                  value={createForm.incident_at}
                  onChange={(e) =>
                    setCreateForm((p) => ({ ...p, incident_at: e.target.value }))
                  }
                  className="mt-1 w-full rounded-xl border border-moss-200 px-3 py-2"
                />
              </label>

              <label className="block">
                <span className="font-medium text-slate-700">Road Segment (Optional)</span>
                <select
                  value={createForm.road_segment_id}
                  onChange={(e) =>
                    setCreateForm((p) => ({ ...p, road_segment_id: e.target.value }))
                  }
                  className="mt-1 w-full rounded-xl border border-moss-200 px-3 py-2"
                >
                  <option value="">Unassigned</option>
                  {roadSegments.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.code} — {s.name}
                    </option>
                  ))}
                </select>
              </label>

              <label className="block">
                <span className="font-medium text-slate-700">Latitude * (-90..90)</span>
                <input
                  type="number"
                  step="any"
                  min="-90"
                  max="90"
                  required
                  placeholder="e.g. 11.5901"
                  value={createForm.latitude}
                  onChange={(e) => setCreateForm((p) => ({ ...p, latitude: e.target.value }))}
                  className="mt-1 w-full rounded-xl border border-moss-200 px-3 py-2"
                />
              </label>

              <label className="block">
                <span className="font-medium text-slate-700">Longitude * (-180..180)</span>
                <input
                  type="number"
                  step="any"
                  min="-180"
                  max="180"
                  required
                  placeholder="e.g. 76.5492"
                  value={createForm.longitude}
                  onChange={(e) => setCreateForm((p) => ({ ...p, longitude: e.target.value }))}
                  className="mt-1 w-full rounded-xl border border-moss-200 px-3 py-2"
                />
              </label>

              <div className="flex items-end">
                <button
                  type="button"
                  disabled={!createForm.road_segment_id}
                  onClick={handleUseSegmentMidpoint}
                  className="w-full rounded-xl border border-moss-200 bg-moss-50 px-3 py-2 font-medium text-slate-700 transition hover:bg-moss-100 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  Fill Corridor Midpoint
                </button>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <label className="block">
                <span className="font-medium text-slate-700">Country Code (ISO)</span>
                <input
                  type="text"
                  maxLength={8}
                  placeholder="e.g. IND, KEN, CAN, AUS"
                  value={createForm.country_code}
                  onChange={(e) =>
                    setCreateForm((p) => ({ ...p, country_code: e.target.value.toUpperCase() }))
                  }
                  className="mt-1 w-full rounded-xl border border-moss-200 px-3 py-2"
                />
              </label>

              <label className="block">
                <span className="font-medium text-slate-700">Region / Province (Optional)</span>
                <input
                  type="text"
                  placeholder="State, province, or oblast"
                  value={createForm.admin_region}
                  onChange={(e) =>
                    setCreateForm((p) => ({ ...p, admin_region: e.target.value }))
                  }
                  className="mt-1 w-full rounded-xl border border-moss-200 px-3 py-2"
                />
              </label>

              <label className="block">
                <span className="font-medium text-slate-700">District / County (Optional)</span>
                <input
                  type="text"
                  placeholder="District or county"
                  value={createForm.district_name}
                  onChange={(e) =>
                    setCreateForm((p) => ({ ...p, district_name: e.target.value }))
                  }
                  className="mt-1 w-full rounded-xl border border-moss-200 px-3 py-2"
                />
              </label>

              <label className="block">
                <span className="font-medium text-slate-700">Park / Reserve (Optional)</span>
                <input
                  type="text"
                  placeholder="National park or reserve"
                  value={createForm.park_name}
                  onChange={(e) =>
                    setCreateForm((p) => ({ ...p, park_name: e.target.value }))
                  }
                  className="mt-1 w-full rounded-xl border border-moss-200 px-3 py-2"
                />
              </label>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <label className="block">
                <span className="font-medium text-slate-700">Reporter Name</span>
                <input
                  type="text"
                  placeholder="Optional name"
                  value={createForm.reporter_name}
                  onChange={(e) =>
                    setCreateForm((p) => ({ ...p, reporter_name: e.target.value }))
                  }
                  className="mt-1 w-full rounded-xl border border-moss-200 px-3 py-2"
                />
              </label>

              <label className="block">
                <span className="font-medium text-slate-700">Reporter Role</span>
                <select
                  value={createForm.reporter_role}
                  onChange={(e) =>
                    setCreateForm((p) => ({ ...p, reporter_role: e.target.value }))
                  }
                  className="mt-1 w-full rounded-xl border border-moss-200 px-3 py-2"
                >
                  <option value="community">Community</option>
                  <option value="ranger">Ranger</option>
                  <option value="researcher">Researcher</option>
                  <option value="traffic_authority">Traffic Authority</option>
                  <option value="anonymous">Anonymous</option>
                </select>
              </label>

              <label className="block">
                <span className="font-medium text-slate-700">
                  Evidence Refs (comma-separated)
                </span>
                <input
                  type="text"
                  placeholder="e.g. cam_img_01.jpg, log_42"
                  value={createForm.evidence_references}
                  onChange={(e) =>
                    setCreateForm((p) => ({ ...p, evidence_references: e.target.value }))
                  }
                  className="mt-1 w-full rounded-xl border border-moss-200 px-3 py-2"
                />
              </label>
            </div>

            <label className="block">
              <span className="font-medium text-slate-700">Description</span>
              <textarea
                rows={2}
                placeholder="Describe wildlife movement, road conditions, or observed evidence..."
                value={createForm.description}
                onChange={(e) =>
                  setCreateForm((p) => ({ ...p, description: e.target.value }))
                }
                className="mt-1 w-full rounded-xl border border-moss-200 px-3 py-2"
              />
            </label>

            <div className="flex justify-end gap-2">
              <button
                type="submit"
                disabled={submitting}
                className="rounded-xl bg-canopy-900 px-4 py-2 font-semibold text-white transition hover:bg-canopy-800 disabled:opacity-60"
              >
                {submitting ? "Submitting..." : "Submit Report (Status: Submitted)"}
              </button>
            </div>
          </form>
        )}
      </section>

      {error && <ErrorBanner title="Failed to Load Incidents" message={error} onRetry={loadIncidents} />}

      {/* Table + Review Drawer */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="overflow-hidden rounded-2xl border border-moss-200 bg-white shadow-sm lg:col-span-7">
          {loading ? (
            <LoadingState message="Loading wildlife incident reports..." />
          ) : incidentsData.items.length === 0 ? (
            <div className="p-8">
              <EmptyState
                icon={AlertTriangle}
                title="No incident reports found"
                description="Try clearing filters or click 'Report Incident' to submit a wildlife report."
              />
            </div>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-moss-100 text-left text-xs">
                  <thead className="bg-moss-50/70 text-slate-500">
                    <tr>
                      <th className="px-4 py-3 font-semibold">Incident</th>
                      <th className="px-3 py-3 font-semibold">Type &amp; Provenance</th>
                      <th className="px-3 py-3 font-semibold">Status</th>
                      <th className="px-3 py-3 font-semibold">Flags</th>
                      <th className="px-4 py-3 font-semibold">Observed</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-moss-100">
                    {incidentsData.items.map((inc) => {
                      const isSelected = selectedIncident?.id === inc.id;
                      return (
                        <tr
                          key={inc.id}
                          tabIndex={0}
                          aria-selected={isSelected}
                          onClick={() => selectIncident(inc)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter" || e.key === " ") {
                              e.preventDefault();
                              selectIncident(inc);
                            }
                          }}
                          className={`cursor-pointer transition focus:bg-emerald-50 focus:outline-none ${
                            isSelected ? "bg-emerald-50/70" : "hover:bg-moss-50/60"
                          }`}
                        >
                          <td className="px-4 py-3">
                            <div className="font-semibold text-slate-900">
                              #{inc.id} · {formatSpeciesName(inc.species)} ({inc.animal_count})
                            </div>
                            <div className="text-[11px] text-slate-500">
                              {inc.road_segment_id
                                ? segmentNameMap.get(inc.road_segment_id) ||
                                  `Segment #${inc.road_segment_id}`
                                : "No segment assigned"}
                            </div>
                          </td>
                          <td className="px-3 py-3">
                            <div className="flex flex-col items-start gap-1">
                              <IncidentTypeBadge type={inc.incident_type} />
                              <DataProvenanceBadge
                                isSynthetic={inc.is_synthetic}
                                label={inc.is_synthetic ? "SYNTHETIC" : "REAL"}
                              />
                            </div>
                          </td>
                          <td className="px-3 py-3">
                            <IncidentStatusBadge status={inc.status} />
                          </td>
                          <td className="px-3 py-3">
                            {inc.is_flagged_duplicate ? (
                              <span className="inline-flex items-center gap-1 rounded-full border border-amber-300 bg-amber-50 px-2 py-0.5 text-[11px] font-semibold text-amber-900">
                                <Copy className="h-3 w-3" aria-hidden="true" />
                                Dup #{inc.possible_duplicate_of_id}
                              </span>
                            ) : (
                              <span className="text-slate-400">—</span>
                            )}
                          </td>
                          <td className="px-4 py-3 text-slate-600">
                            {formatDateTime(inc.incident_at)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <Pagination
                total={incidentsData.total}
                limit={incidentsData.limit}
                offset={incidentsData.offset}
                onPageChange={(nextOffset) => setOffset(nextOffset)}
              />
            </>
          )}
        </div>

        {/* Review & Details Panel */}
        <div className="rounded-2xl border border-moss-200 bg-white p-5 shadow-sm lg:col-span-5">
          {!selectedIncident ? (
            <EmptyState
              icon={ClipboardCheck}
              title="Select an incident to inspect or review"
              description="Review verification status, inspect duplicate flags, edit submitted fields, or trigger verified risk updates."
            />
          ) : (
            <div className="space-y-4 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-moss-100 pb-3">
                <div>
                  <span className="font-mono text-sm font-bold text-slate-900">
                    Incident #{selectedIncident.id}
                  </span>
                  <p className="text-slate-600">
                    {formatSpeciesName(selectedIncident.species)} ×{" "}
                    {selectedIncident.animal_count}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <IncidentStatusBadge status={selectedIncident.status} />
                  {selectedIncident.status !== "rejected" && (
                    <button
                      type="button"
                      onClick={() => setEditMode((v) => !v)}
                      className="inline-flex items-center gap-1 rounded-lg border border-moss-200 px-2.5 py-1 font-medium text-slate-700 hover:bg-moss-50"
                    >
                      <Edit3 className="h-3 w-3" aria-hidden="true" />
                      {editMode ? "Cancel Edit" : "Edit"}
                    </button>
                  )}
                </div>
              </div>

              {selectedIncident.is_flagged_duplicate && (
                <div className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-amber-950">
                  <p className="font-semibold">Possible Duplicate Flagged</p>
                  <p className="mt-1">{selectedIncident.duplicate_flag_reason}</p>
                </div>
              )}

              {actionError && <ErrorBanner title="Action Error" message={actionError} />}

              {actionResult && (
                <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-emerald-950">
                  <div className="flex items-center gap-1.5 font-semibold">
                    <CheckCircle2 className="h-4 w-4 text-emerald-600" aria-hidden="true" />
                    <span>Review / Update Applied</span>
                  </div>
                  <p className="mt-1">{actionResult.note}</p>
                  {actionResult.riskUpdate && (
                    <div className="mt-2 flex flex-wrap items-center gap-2 rounded-lg bg-white p-2">
                      <RiskBadge level={actionResult.riskUpdate.risk_category} />
                      <span className="font-mono font-semibold">
                        Score: {formatPercent(actionResult.riskUpdate.risk_score)}
                      </span>
                      <span className="text-slate-500">
                        ({actionResult.riskUpdate.model_version})
                      </span>
                    </div>
                  )}
                </div>
              )}

              {editMode ? (
                <form onSubmit={handleSaveEdit} className="space-y-3 rounded-xl bg-moss-50 p-3">
                  <p className="font-semibold text-slate-900">Edit Factual Details</p>
                  <div className="grid grid-cols-2 gap-2">
                    <label className="block">
                      <span className="font-medium text-slate-700">Species</span>
                      <input
                        type="text"
                        value={editForm.species}
                        onChange={(e) =>
                          setEditForm((p) => ({ ...p, species: e.target.value }))
                        }
                        className="mt-1 w-full rounded-lg border border-moss-200 bg-white px-2.5 py-1.5"
                      />
                    </label>
                    <label className="block">
                      <span className="font-medium text-slate-700">Animal Count</span>
                      <input
                        type="number"
                        min="1"
                        max="500"
                        value={editForm.animal_count}
                        onChange={(e) =>
                          setEditForm((p) => ({ ...p, animal_count: e.target.value }))
                        }
                        className="mt-1 w-full rounded-lg border border-moss-200 bg-white px-2.5 py-1.5"
                      />
                    </label>
                    <label className="block">
                      <span className="font-medium text-slate-700">Incident Type</span>
                      <select
                        value={editForm.incident_type}
                        onChange={(e) =>
                          setEditForm((p) => ({ ...p, incident_type: e.target.value }))
                        }
                        className="mt-1 w-full rounded-lg border border-moss-200 bg-white px-2.5 py-1.5"
                      >
                        <option value="wildlife_sighting">Wildlife Sighting</option>
                        <option value="confirmed_collision">Confirmed Collision</option>
                        <option value="roadside_detection">Roadside Detection</option>
                        <option value="unverified_community_report">
                          Unverified Community Report
                        </option>
                      </select>
                    </label>
                    <label className="block">
                      <span className="font-medium text-slate-700">Road Segment</span>
                      <select
                        value={editForm.road_segment_id}
                        onChange={(e) =>
                          setEditForm((p) => ({ ...p, road_segment_id: e.target.value }))
                        }
                        className="mt-1 w-full rounded-lg border border-moss-200 bg-white px-2.5 py-1.5"
                      >
                        <option value="">Unassigned</option>
                        {roadSegments.map((s) => (
                          <option key={s.id} value={s.id}>
                            {s.code}
                          </option>
                        ))}
                      </select>
                    </label>
                  </div>
                  <label className="block">
                    <span className="font-medium text-slate-700">Description</span>
                    <textarea
                      rows={2}
                      value={editForm.description}
                      onChange={(e) =>
                        setEditForm((p) => ({ ...p, description: e.target.value }))
                      }
                      className="mt-1 w-full rounded-lg border border-moss-200 bg-white px-2.5 py-1.5"
                    />
                  </label>
                  <button
                    type="submit"
                    disabled={actionLoading}
                    className="rounded-lg bg-emerald-600 px-3 py-1.5 font-semibold text-white hover:bg-emerald-700"
                  >
                    {actionLoading ? "Saving..." : "Save Changes"}
                  </button>
                </form>
              ) : (
                <div className="space-y-2 rounded-xl bg-moss-50/70 p-3.5 text-slate-700">
                  <div className="flex flex-wrap gap-1.5">
                    <IncidentTypeBadge type={selectedIncident.incident_type} />
                    <DataProvenanceBadge
                      isSynthetic={selectedIncident.is_synthetic}
                      label={selectedIncident.is_synthetic ? "SYNTHETIC" : "REAL REPORT"}
                    />
                  </div>
                  <p>
                    <strong>Coordinates:</strong>{" "}
                    <span className="font-mono">
                      {selectedIncident.latitude.toFixed(5)},{" "}
                      {selectedIncident.longitude.toFixed(5)}
                    </span>
                  </p>
                  <p>
                    <strong>Observed:</strong> {formatDateTime(selectedIncident.incident_at)}
                  </p>
                  <p>
                    <strong>Reporter:</strong> {selectedIncident.reporter_name || "Unspecified"}{" "}
                    ({selectedIncident.reporter_role})
                  </p>
                  {selectedIncident.description && (
                    <p>
                      <strong>Description:</strong> {selectedIncident.description}
                    </p>
                  )}
                  {selectedIncident.evidence_references?.length > 0 && (
                    <p>
                      <strong>Evidence:</strong>{" "}
                      <span className="font-mono">
                        {selectedIncident.evidence_references.join(", ")}
                      </span>
                    </p>
                  )}
                  {selectedIncident.reviewed_by && (
                    <p>
                      <strong>Last Review:</strong> {selectedIncident.reviewed_by} at{" "}
                      {formatDateTime(selectedIncident.reviewed_at)}
                      {selectedIncident.review_notes
                        ? ` — "${selectedIncident.review_notes}"`
                        : ""}
                    </p>
                  )}
                </div>
              )}

              {/* Authorized Review Workflow */}
              <form
                onSubmit={handleReviewSubmit}
                className="space-y-3 border-t border-moss-200 pt-4"
              >
                <h3 className="text-sm font-semibold text-slate-900">
                  Review &amp; Status Transition
                </h3>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <label className="block">
                    <span className="font-medium text-slate-700">Target Status</span>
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
                      placeholder="e.g. Ranger Supervisor"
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
                    placeholder="Verification rationale or audit note"
                    value={reviewForm.review_notes}
                    onChange={(e) =>
                      setReviewForm((p) => ({ ...p, review_notes: e.target.value }))
                    }
                    className="mt-1 w-full rounded-xl border border-moss-200 px-3 py-2"
                  />
                </label>

                {selectedIncident.is_flagged_duplicate && (
                  <label className="inline-flex cursor-pointer items-center gap-2 font-medium text-slate-700">
                    <input
                      type="checkbox"
                      checked={reviewForm.clear_duplicate_flag}
                      onChange={(e) =>
                        setReviewForm((p) => ({
                          ...p,
                          clear_duplicate_flag: e.target.checked,
                        }))
                      }
                      className="rounded border-moss-200 text-emerald-600 focus:ring-emerald-500"
                    />
                    Clear duplicate flag after inspection
                  </label>
                )}

                <button
                  type="submit"
                  disabled={actionLoading || allowedNextStatuses.length === 0}
                  className="w-full rounded-xl bg-canopy-900 px-4 py-2.5 font-semibold text-white transition hover:bg-canopy-800 disabled:opacity-50"
                >
                  {actionLoading ? "Applying Review..." : "Submit Review Decision"}
                </button>
              </form>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
