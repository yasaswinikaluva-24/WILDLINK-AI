import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertCircle,
  Camera,
  CheckCircle2,
  ClipboardList,
  Clock,
  Copy,
  Flame,
  MapPin,
  Route,
} from "lucide-react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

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
import { StatCard } from "../components/common/StatCard";
import {
  DisclaimerBanner,
  EmptyState,
  ErrorBanner,
  LoadingState,
} from "../components/common/StateNotice";
import { formatDateTime, formatPercent, formatSpeciesName } from "../utils/formatters";

export function DashboardPage({ onHealthUpdate, registerRefresh }) {
  const [globalFilters, setGlobalFilters] = useState({ ...EMPTY_GLOBAL_FILTERS });
  const [state, setState] = useState({
    loading: true,
    error: null,
    health: null,
    cameras: [],
    roadSegments: [],
    segmentRisks: [],
    summary: null,
    hotspots: null,
    trends: null,
    detections: null,
    recentIncidents: [],
    coverage: null,
    continents: [],
    sources: [],
  });

  const loadDashboard = useCallback(async () => {
    setState((prev) => ({ ...prev, loading: true, error: null }));
    const scopeParams = toGlobalApiParams(globalFilters);
    try {
      const [
        health,
        cameras,
        roadSegments,
        segmentRisks,
        summary,
        hotspots,
        trends,
        detections,
        incidentsResp,
        coverage,
        continents,
        sources,
      ] = await Promise.all([
        wildlinkApi.getHealth(),
        wildlinkApi.getCameras(),
        wildlinkApi.getRoadSegments(scopeParams),
        wildlinkApi.getRoadSegmentRisks(scopeParams),
        wildlinkApi.getAnalyticsSummary(scopeParams),
        wildlinkApi.getAnalyticsHotspots({ include_unverified: false, ...scopeParams }),
        wildlinkApi.getAnalyticsTrends({ granularity: "day", include_unverified: false, ...scopeParams }),
        wildlinkApi.getDetections({ limit: 8, ...scopeParams }),
        wildlinkApi.getIncidents({ limit: 6, ...scopeParams }),
        wildlinkApi.getGlobalCoverage?.().catch(() => null),
        wildlinkApi.getContinents?.().catch(() => []),
        wildlinkApi.getDatasetSources?.().catch(() => []),
      ]);

      onHealthUpdate?.(health);
      setState({
        loading: false,
        error: null,
        health,
        cameras,
        roadSegments,
        segmentRisks,
        summary,
        hotspots,
        trends,
        detections,
        recentIncidents: incidentsResp?.items || [],
        coverage: coverage || null,
        continents: continents || [],
        sources: sources || [],
      });
    } catch (err) {
      onHealthUpdate?.(null);
      setState((prev) => ({
        ...prev,
        loading: false,
        error: err?.message || "Failed to load dashboard telemetry from backend.",
      }));
    }
  }, [globalFilters, onHealthUpdate]);

  useEffect(() => {
    loadDashboard();
  }, [loadDashboard]);

  useEffect(() => {
    registerRefresh?.(loadDashboard);
  }, [registerRefresh, loadDashboard]);

  if (state.loading && !state.summary) {
    return <LoadingState message="Connecting to WILDLINK AI telemetry and SQLite metrics..." />;
  }

  if (state.error && !state.summary) {
    return (
      <ErrorBanner
        title="Backend Telemetry Unavailable"
        message={state.error}
        onRetry={loadDashboard}
      />
    );
  }

  const summary = state.summary;
  const statusCounts = summary?.status_breakdown || {};
  const verifiedCount = statusCounts.verified ?? 0;
  const pendingCount = (statusCounts.submitted ?? 0) + (statusCounts.under_review ?? 0);
  const duplicateCount = summary?.flagged_duplicates ?? 0;
  const totalIncidents = summary?.total_incidents ?? 0;
  const detectionItems = state.detections?.items || [];
  const totalDetections = state.detections?.total ?? 0;
  const activeCameras = state.cameras.filter((c) => c.status === "active").length;
  const hasSyntheticSeed =
    state.roadSegments.some((s) => s.is_synthetic) ||
    detectionItems.some((d) => d.is_synthetic) ||
    (summary?.synthetic_incidents ?? 0) > 0;

  return (
    <div className="space-y-4 sm:space-y-5">
      {state.error && (
        <ErrorBanner title="Refresh Warning" message={state.error} onRetry={loadDashboard} />
      )}

      {hasSyntheticSeed && (
        <DisclaimerBanner
          tone="warning"
          title="Synthetic Development Dataset Notice"
          items={[
            `Road segments (${state.roadSegments.filter((s) => s.is_synthetic).length}/${state.roadSegments.length}), seeded cameras (${state.cameras.filter((c) => c.is_synthetic).length}/${state.cameras.length}), and synthetic incidents (${summary?.synthetic_incidents ?? 0}) are labelled for development/testing.`,
            `Real manual incident reports currently stored: ${summary?.real_incidents ?? 0}. Baseline risk scores use the Module 2 synthetic-trained model.`,
          ]}
        />
      )}

      <GlobalFilterBar
        filters={globalFilters}
        onChange={setGlobalFilters}
        onReset={() => setGlobalFilters({ ...EMPTY_GLOBAL_FILTERS })}
        showHierarchyDetails={false}
        showSpecies={true}
        showDates={true}
        title="Global & Country Dashboard Scope"
      />

      {/* Global Coverage & Continents Telemetry */}
      {state.coverage && (
        <section className="rounded-2xl border border-moss-200 bg-white p-5 shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Global Coverage &amp; Data Provenance
              </h2>
              <p className="text-xs text-slate-500">
                Boundary Reference: {state.coverage.boundary_source_name} ({state.coverage.boundary_source_license})
              </p>
            </div>
            <span className="rounded-full bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-800">
              {state.coverage.countries_with_corridors} / {state.coverage.total_reference_countries} Countries with Corridors
            </span>
          </div>

          <div className="mt-4 grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
            <div className="rounded-xl bg-moss-50 p-3">
              <span className="text-slate-500">Countries w/ Verified Real Data</span>
              <p className="mt-0.5 font-mono text-base font-bold text-emerald-800">
                {state.coverage.countries_with_real_verified_incidents}
              </p>
            </div>
            <div className="rounded-xl bg-moss-50 p-3">
              <span className="text-slate-500">Countries Synthetic-Only</span>
              <p className="mt-0.5 font-mono text-base font-bold text-amber-700">
                {state.coverage.countries_synthetic_only}
              </p>
            </div>
            <div className="rounded-xl bg-moss-50 p-3">
              <span className="text-slate-500">Verified Real Incidents</span>
              <p className="mt-0.5 font-mono text-base font-bold text-slate-900">
                {state.coverage.verified_real_incidents}
              </p>
            </div>
            <div className="rounded-xl bg-moss-50 p-3">
              <span className="text-slate-500">Unverified Real Reports</span>
              <p className="mt-0.5 font-mono text-base font-bold text-slate-900">
                {state.coverage.unverified_real_reports}
              </p>
            </div>
          </div>

          {state.continents.length > 0 && (
            <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
              {state.continents.map((cont) => (
                <button
                  key={cont.continent_code}
                  type="button"
                  onClick={() =>
                    setGlobalFilters((prev) => ({
                      ...EMPTY_GLOBAL_FILTERS,
                      continent_code:
                        prev.continent_code === cont.continent_code ? "" : cont.continent_code,
                    }))
                  }
                  className={`rounded-xl border p-2.5 text-left text-xs transition ${
                    globalFilters.continent_code === cont.continent_code
                      ? "border-emerald-600 bg-emerald-50"
                      : "border-moss-200 bg-moss-50/40 hover:border-emerald-300"
                  }`}
                >
                  <div className="font-semibold text-slate-900">{cont.name}</div>
                  <div className="mt-1 text-[11px] text-slate-600">
                    {cont.road_segment_count} corridors · {cont.verified_incident_count} verified
                  </div>
                </button>
              ))}
            </div>
          )}

          {state.sources.length > 0 && (
            <details className="mt-4 rounded-xl border border-moss-200 bg-moss-50/50 p-3 text-xs">
              <summary className="cursor-pointer font-semibold text-canopy-900">
                Lawful External Data Connectors &amp; Licenses ({state.sources.length} Registered)
              </summary>
              <div className="mt-3 grid grid-cols-1 gap-2 md:grid-cols-2">
                {state.sources.map((src) => (
                  <div key={src.source_key} className="rounded-lg border border-moss-200 bg-white p-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-slate-900">{src.source_name}</span>
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-700">
                        {src.connector_status}
                      </span>
                    </div>
                    <p className="mt-1 text-[11px] text-slate-600">License: {src.license_name}</p>
                    <p className="mt-0.5 text-[11px] text-slate-500">{src.limitations}</p>
                  </div>
                ))}
              </div>
            </details>
          )}
        </section>
      )}

      {/* KPI Grid */}
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          title="Total Incidents"
          value={totalIncidents}
          subtitle={`${summary?.real_incidents ?? 0} real · ${summary?.synthetic_incidents ?? 0} synthetic`}
          icon={ClipboardList}
          accent="emerald"
        />
        <StatCard
          title="Verified Incidents"
          value={verifiedCount}
          subtitle={`${statusCounts.rejected ?? 0} rejected after review`}
          icon={CheckCircle2}
          accent="emerald"
        />
        <StatCard
          title="Pending & Duplicates"
          value={pendingCount}
          subtitle={`${duplicateCount} flagged possible duplicate(s)`}
          icon={pendingCount > 0 || duplicateCount > 0 ? Copy : Clock}
          accent="amber"
        />
        <StatCard
          title="Wildlife Detections"
          value={totalDetections}
          subtitle={`${activeCameras}/${state.cameras.length} stations active`}
          icon={Camera}
          accent="slate"
        />
      </section>

      {/* Road Segment Risk Overview + Historical Trend */}
      <section className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="rounded-2xl border border-moss-200 bg-white p-5 shadow-sm lg:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Road Segment Risk Overview
              </h2>
              <p className="text-xs text-slate-500">
                Latest stored or baseline risk assessments across {state.segmentRisks.length}{" "}
                corridors
              </p>
            </div>
            <Link
              to="/map"
              className="inline-flex items-center gap-1.5 rounded-xl bg-canopy-900 px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-canopy-800"
            >
              <MapPin className="h-3.5 w-3.5" aria-hidden="true" />
              Open Map
            </Link>
          </div>

          {state.segmentRisks.length === 0 ? (
            <div className="mt-4">
              <EmptyState
                icon={Route}
                title="No road segments registered"
                description="Seed or register monitored wildlife road corridors in the backend."
              />
            </div>
          ) : (
            <div className="mt-4 overflow-x-auto">
              <table className="min-w-full divide-y divide-moss-100 text-left text-xs">
                <thead>
                  <tr className="text-slate-500">
                    <th className="py-2 pr-3 font-semibold">Segment</th>
                    <th className="py-2 pr-3 font-semibold">Risk</th>
                    <th className="py-2 pr-3 font-semibold">Score</th>
                    <th className="py-2 pr-3 font-semibold">Hist. Incidents</th>
                    <th className="py-2 font-semibold">Source</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-moss-100">
                  {state.segmentRisks.map((seg) => (
                    <tr key={seg.road_segment_id} className="hover:bg-moss-50/70">
                      <td className="py-2.5 pr-3">
                        <div className="font-semibold text-slate-900">{seg.code}</div>
                        <div className="text-[11px] text-slate-500">{seg.name}</div>
                      </td>
                      <td className="py-2.5 pr-3">
                        <RiskBadge level={seg.risk_category} />
                      </td>
                      <td className="py-2.5 pr-3 font-mono font-semibold text-slate-800">
                        {formatPercent(seg.risk_score)}
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-slate-700">
                        {seg.historical_incident_count}
                      </td>
                      <td className="py-2.5">
                        <DataProvenanceBadge
                          isSynthetic={seg.is_synthetic_model}
                          label={
                            seg.prediction_source === "stored_prediction"
                              ? "Stored (Synthetic Model)"
                              : "Baseline (Synthetic Model)"
                          }
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="rounded-2xl border border-moss-200 bg-white p-5 shadow-sm lg:col-span-5">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Verified Incident Trends
              </h2>
              <p className="text-xs text-slate-500">
                Historical daily incident reports (excludes unverified entries)
              </p>
            </div>
            <Link
              to="/analytics"
              className="text-xs font-semibold text-emerald-700 hover:text-emerald-800"
            >
              Full Analytics &rarr;
            </Link>
          </div>

          <div className="mt-4 h-56">
            {!state.trends?.trends || state.trends.trends.length === 0 ? (
              <EmptyState
                icon={Flame}
                title="No verified incident trend points yet"
                description="Submit and verify wildlife incidents in Incident Management to chart historical trends."
              />
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={state.trends.trends}>
                  <defs>
                    <linearGradient id="wildlinkTrendGrad" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#059669" stopOpacity={0.35} />
                      <stop offset="95%" stopColor="#059669" stopOpacity={0.02} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="period" tick={{ fontSize: 11 }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Area
                    type="monotone"
                    dataKey="verified_incidents"
                    name="Verified Incidents"
                    stroke="#059669"
                    strokeWidth={2}
                    fill="url(#wildlinkTrendGrad)"
                  />
                  <Area
                    type="monotone"
                    dataKey="confirmed_collisions"
                    name="Confirmed Collisions"
                    stroke="#DC2626"
                    strokeWidth={2}
                    fillOpacity={0}
                  />
                </AreaChart>
              </ResponsiveContainer>
            )}
          </div>
        </div>
      </section>

      {/* Historical Hotspots + Recent Incidents + Recent Detections */}
      <section className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="rounded-2xl border border-moss-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-slate-900">Historical Hotspots</h2>
            <span className="font-mono text-xs text-slate-500">
              r={state.hotspots?.cluster_radius_meters ?? 1000}m
            </span>
          </div>
          <p className="mt-0.5 text-xs text-slate-500">
            Past verified spatial clusters only (not future risk proof)
          </p>

          <div className="mt-4 space-y-3">
            {!state.hotspots?.hotspots || state.hotspots.hotspots.length === 0 ? (
              <EmptyState
                icon={MapPin}
                title="No verified hotspot clusters"
                description="Verify incident reports to compute historical hotspot clusters."
              />
            ) : (
              state.hotspots.hotspots.slice(0, 4).map((cluster) => (
                <div
                  key={cluster.cluster_id}
                  className="rounded-xl border border-moss-200 bg-moss-50/70 p-3 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">
                      Cluster #{cluster.cluster_id}{" "}
                      {cluster.nearest_road_segment_code
                        ? `(${cluster.nearest_road_segment_code})`
                        : ""}
                    </span>
                    <span className="font-mono font-semibold text-emerald-800">
                      {cluster.verified_count} verified
                    </span>
                  </div>
                  <p className="mt-1 font-mono text-[11px] text-slate-600">
                    {cluster.center_lat.toFixed(4)}, {cluster.center_lng.toFixed(4)}
                  </p>
                  <p className="mt-1 text-slate-600">
                    Collisions: {cluster.confirmed_collision_count} · Species:{" "}
                    {Object.entries(cluster.species_breakdown || {})
                      .map(([sp, count]) => `${formatSpeciesName(sp)} (${count})`)
                      .join(", ")}
                  </p>
                </div>
              ))
            )}
          </div>
        </div>

        <div className="rounded-2xl border border-moss-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-slate-900">Recent Incidents</h2>
            <Link
              to="/incidents"
              className="text-xs font-semibold text-emerald-700 hover:text-emerald-800"
            >
              Manage &rarr;
            </Link>
          </div>
          <div className="mt-4 space-y-3">
            {state.recentIncidents.length === 0 ? (
              <EmptyState
                icon={AlertCircle}
                title="No incident reports submitted"
                description="Submit manual wildlife sightings or collision reports in Incidents & Review."
              />
            ) : (
              state.recentIncidents.map((inc) => (
                <div
                  key={inc.id}
                  className="rounded-xl border border-moss-200 p-3 text-xs transition hover:border-emerald-300"
                >
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <span className="font-semibold text-slate-900">
                      #{inc.id} · {formatSpeciesName(inc.species)} ({inc.animal_count})
                    </span>
                    <IncidentStatusBadge status={inc.status} />
                  </div>
                  <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                    <IncidentTypeBadge type={inc.incident_type} />
                    <DataProvenanceBadge
                      isSynthetic={inc.is_synthetic}
                      label={inc.is_synthetic ? "SYNTHETIC" : "REAL"}
                    />
                  </div>
                  <p className="mt-1.5 text-[11px] text-slate-500">
                    {formatDateTime(inc.incident_at)}
                  </p>
                </div>
              ))
            )}
          </div>
        </div>

        <div className="rounded-2xl border border-moss-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-slate-900">Recent Detections</h2>
            <Link
              to="/detections"
              className="text-xs font-semibold text-emerald-700 hover:text-emerald-800"
            >
              Detection Lab &rarr;
            </Link>
          </div>
          <div className="mt-4 space-y-3">
            {detectionItems.length === 0 ? (
              <EmptyState
                icon={Camera}
                title="No detection records"
                description="Upload roadside wildlife imagery in Detection Lab."
              />
            ) : (
              detectionItems.slice(0, 5).map((det) => (
                <div
                  key={det.id}
                  className="rounded-xl border border-moss-200 p-3 text-xs transition hover:border-emerald-300"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900">
                      {formatSpeciesName(det.species)} × {det.animal_count}
                    </span>
                    <span className="font-mono text-[11px] font-semibold text-emerald-700">
                      {det.confidence != null ? formatPercent(det.confidence) : "Manual"}
                    </span>
                  </div>
                  <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                    <span className="rounded-md bg-moss-100 px-2 py-0.5 text-[11px] font-medium text-slate-700">
                      {det.source_type}
                    </span>
                    <DataProvenanceBadge
                      isSynthetic={det.is_synthetic}
                      label={det.is_synthetic ? "SYNTHETIC" : "UPLOAD"}
                    />
                  </div>
                  <p className="mt-1.5 text-[11px] text-slate-500">
                    Segment #{det.road_segment_id} · {formatDateTime(det.observed_at)}
                  </p>
                </div>
              ))
            )}
          </div>
        </div>
      </section>
    </div>
  );
}
