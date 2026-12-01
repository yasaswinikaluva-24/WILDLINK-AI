import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { BarChart3, Flame, SunMoon } from "lucide-react";

import { wildlinkApi } from "../api/client";
import { DataProvenanceBadge, RiskBadge } from "../components/common/Badge";
import {
  EMPTY_GLOBAL_FILTERS,
  GlobalFilterBar,
  toGlobalApiParams,
} from "../components/common/GlobalFilterBar";
import {
  DisclaimerBanner,
  EmptyState,
  ErrorBanner,
  LoadingState,
} from "../components/common/StateNotice";
import {
  formatSpeciesName,
  getRiskStyle,
} from "../utils/formatters";

export function AnalyticsPage({ onHealthUpdate, registerRefresh }) {
  const [granularity, setGranularity] = useState("day");
  const [includeUnverified, setIncludeUnverified] = useState(false);
  const [includeSynthetic, setIncludeSynthetic] = useState(true);
  const [globalFilters, setGlobalFilters] = useState({ ...EMPTY_GLOBAL_FILTERS });

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [summary, setSummary] = useState(null);
  const [hotspots, setHotspots] = useState(null);
  const [trends, setTrends] = useState(null);
  const [segmentRisks, setSegmentRisks] = useState([]);

  const loadAnalytics = useCallback(async () => {
    setLoading(true);
    setError(null);
    const scopeParams = toGlobalApiParams(globalFilters);
    try {
      const [health, sumResp, hotResp, trResp, riskResp] = await Promise.all([
        wildlinkApi.getHealth(),
        wildlinkApi.getAnalyticsSummary({ include_synthetic: includeSynthetic, ...scopeParams }),
        wildlinkApi.getAnalyticsHotspots({
          include_unverified: includeUnverified,
          include_synthetic: includeSynthetic,
          ...scopeParams,
        }),
        wildlinkApi.getAnalyticsTrends({
          granularity,
          include_unverified: includeUnverified,
          include_synthetic: includeSynthetic,
          ...scopeParams,
        }),
        wildlinkApi.getRoadSegmentRisks(scopeParams),
      ]);
      onHealthUpdate?.(health);
      setSummary(sumResp);
      setHotspots(hotResp);
      setTrends(trResp);
      setSegmentRisks(riskResp || []);
      setLoading(false);
    } catch (err) {
      onHealthUpdate?.(null);
      setError(err?.message || "Unable to load geospatial and risk analytics.");
      setLoading(false);
    }
  }, [granularity, includeUnverified, includeSynthetic, globalFilters, onHealthUpdate]);

  useEffect(() => {
    loadAnalytics();
  }, [loadAnalytics]);

  useEffect(() => {
    registerRefresh?.(loadAnalytics);
  }, [registerRefresh, loadAnalytics]);

  const statusChartData = useMemo(() => {
    if (!summary?.status_breakdown) return [];
    return Object.entries(summary.status_breakdown).map(([name, count]) => ({
      status: name.replace("_", " "),
      count,
    }));
  }, [summary]);

  const lightingChartData = useMemo(() => {
    if (!trends?.time_of_day_distribution) return [];
    return ["dawn", "day", "dusk", "night"].map((windowName) => ({
      window: windowName.charAt(0).toUpperCase() + windowName.slice(1),
      incidents: trends.time_of_day_distribution[windowName] ?? 0,
    }));
  }, [trends]);

  const speciesChartData = useMemo(() => {
    return (trends?.species_distribution || []).map((item) => ({
      species: formatSpeciesName(item.species),
      incidents: item.incident_count,
      confirmed: item.confirmed_collision_count,
    }));
  }, [trends]);

  const riskChartData = useMemo(() => {
    return segmentRisks.map((seg) => ({
      code: seg.code,
      riskPct: Math.round(seg.risk_score * 100),
      category: seg.risk_category,
    }));
  }, [segmentRisks]);

  if (loading && !summary) {
    return <LoadingState message="Computing historical trends, species counts, and risk analytics..." />;
  }

  if (error && !summary) {
    return (
      <ErrorBanner title="Analytics Unavailable" message={error} onRetry={loadAnalytics} />
    );
  }

  const combinedLimitations = Array.from(
    new Set([
      ...(summary?.limitations || []),
      ...(hotspots?.limitations || []),
      "Module 2 corridor risk scores come from the baseline RandomForest model trained on synthetic development data and are NOT validated forecasts of future collisions.",
    ])
  );

  return (
    <div className="space-y-6">
      {error && <ErrorBanner title="Refresh Warning" message={error} onRetry={loadAnalytics} />}

      <DisclaimerBanner
        tone="warning"
        title="Historical Analytics vs. Validated Future Predictions"
        items={combinedLimitations}
      />

      <GlobalFilterBar
        filters={globalFilters}
        onChange={setGlobalFilters}
        onReset={() => setGlobalFilters({ ...EMPTY_GLOBAL_FILTERS })}
        title="Global Analytics Continent, Country & Species Filters"
      />

      {/* Analytics Controls */}
      <section className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-moss-200 bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-center gap-3 text-xs">
          <span className="font-semibold text-slate-700">Trend Granularity:</span>
          {["day", "week", "month"].map((g) => (
            <button
              key={g}
              type="button"
              onClick={() => setGranularity(g)}
              className={`rounded-xl px-3 py-1.5 font-semibold capitalize transition ${
                granularity === g
                  ? "bg-canopy-900 text-white"
                  : "border border-moss-200 bg-moss-50 text-slate-700 hover:bg-moss-100"
              }`}
            >
              {g}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-4 text-xs">
          <label className="inline-flex cursor-pointer items-center gap-1.5 font-medium text-slate-700">
            <input
              type="checkbox"
              checked={includeUnverified}
              onChange={(e) => setIncludeUnverified(e.target.checked)}
              className="rounded border-moss-200 text-emerald-600 focus:ring-emerald-500"
            />
            Include unverified reports in trends &amp; hotspots
          </label>
          <label className="inline-flex cursor-pointer items-center gap-1.5 font-medium text-slate-700">
            <input
              type="checkbox"
              checked={includeSynthetic}
              onChange={(e) => setIncludeSynthetic(e.target.checked)}
              className="rounded border-moss-200 text-emerald-600 focus:ring-emerald-500"
            />
            Include synthetic records
          </label>
        </div>
      </section>

      {/* Row 1: Incident Trends + Species Distribution */}
      <section className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="rounded-2xl border border-moss-200 bg-white p-5 shadow-sm">
          <h2 className="text-base font-semibold text-slate-900">
            Historical Incident Trends ({granularity})
          </h2>
          <p className="text-xs text-slate-500">
            Past reported incidents grouped by {granularity} ({includeUnverified ? "includes unverified" : "verified only"})
          </p>
          <div className="mt-4 h-64">
            {!trends?.trends || trends.trends.length === 0 ? (
              <EmptyState
                icon={BarChart3}
                title="No incident trend records"
                description="Verify incidents or toggle 'Include unverified reports' to inspect historical reporting curves."
              />
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={trends.trends}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="period" tick={{ fontSize: 11 }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Line
                    type="monotone"
                    dataKey="total_incidents"
                    name="Total"
                    stroke="#0B1F17"
                    strokeWidth={2}
                  />
                  <Line
                    type="monotone"
                    dataKey="verified_incidents"
                    name="Verified"
                    stroke="#059669"
                    strokeWidth={2}
                  />
                  <Line
                    type="monotone"
                    dataKey="confirmed_collisions"
                    name="Confirmed Collisions"
                    stroke="#DC2626"
                    strokeWidth={2}
                  />
                </LineChart>
              </ResponsiveContainer>
            )}
          </div>
        </div>

        <div className="rounded-2xl border border-moss-200 bg-white p-5 shadow-sm">
          <h2 className="text-base font-semibold text-slate-900">
            Species Distribution
          </h2>
          <p className="text-xs text-slate-500">
            Incident count vs. confirmed collisions per species
          </p>
          <div className="mt-4 h-64">
            {speciesChartData.length === 0 ? (
              <EmptyState
                icon={BarChart3}
                title="No species records in current scope"
                description="Submit and review wildlife incident reports to view species distributions."
              />
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={speciesChartData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                  <XAxis dataKey="species" tick={{ fontSize: 11 }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Bar dataKey="incidents" name="Incidents" fill="#059669" radius={[6, 6, 0, 0]} />
                  <Bar
                    dataKey="confirmed"
                    name="Confirmed Collisions"
                    fill="#DC2626"
                    radius={[6, 6, 0, 0]}
                  />
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>
        </div>
      </section>

      {/* Row 2: Status Distribution + Lighting Windows + Segment Risk */}
      <section className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="rounded-2xl border border-moss-200 bg-white p-5 shadow-sm">
          <h2 className="text-base font-semibold text-slate-900">
            Incident Status Distribution
          </h2>
          <p className="text-xs text-slate-500">
            Review workflow state across {summary?.total_incidents ?? 0} reports
          </p>
          <div className="mt-4 h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={statusChartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="status" tick={{ fontSize: 11 }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="count" name="Reports" fill="#194534" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-2xl border border-moss-200 bg-white p-5 shadow-sm">
          <div className="flex items-center gap-2">
            <SunMoon className="h-4 w-4 text-amber-600" aria-hidden="true" />
            <h2 className="text-base font-semibold text-slate-900">
              Temporal &amp; Lighting Patterns
            </h2>
          </div>
          <p className="text-xs text-slate-500">
            Historical incident distribution across dawn, day, dusk, and night
          </p>
          <div className="mt-4 h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={lightingChartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="window" tick={{ fontSize: 11 }} />
                <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="incidents" name="Incidents" fill="#D97706" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-2xl border border-moss-200 bg-white p-5 shadow-sm">
          <h2 className="text-base font-semibold text-slate-900">
            Road Segment Risk Scores
          </h2>
          <p className="text-xs text-slate-500">
            Module 2 baseline risk percentage by corridor
          </p>
          <div className="mt-4 h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={riskChartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="code" tick={{ fontSize: 11 }} />
                <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="riskPct" name="Risk Score (%)" radius={[6, 6, 0, 0]}>
                  {riskChartData.map((entry, idx) => (
                    <Cell key={idx} fill={getRiskStyle(entry.category).hex} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </section>

      {/* Row 3: Contributing Factors & Historical Hotspots */}
      <section className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="rounded-2xl border border-moss-200 bg-white p-5 shadow-sm lg:col-span-6">
          <h2 className="text-base font-semibold text-slate-900">
            Risk Contributing Factors by Corridor
          </h2>
          <p className="text-xs text-slate-500">
            Situational factors surfaced by the Module 2 Scikit-learn risk pipeline
          </p>
          <div className="mt-4 space-y-3">
            {segmentRisks.map((seg) => (
              <div
                key={seg.road_segment_id}
                className="rounded-xl border border-moss-200 p-3.5 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-slate-900">
                    {seg.code} — {seg.name}
                  </span>
                  <div className="flex items-center gap-2">
                    <RiskBadge level={seg.risk_category} />
                    <DataProvenanceBadge
                      isSynthetic={seg.is_synthetic_model}
                      label={seg.is_synthetic_model ? "SYNTHETIC MODEL" : "REAL MODEL"}
                    />
                  </div>
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {(seg.contributing_factors || []).map((factor, idx) => (
                    <span
                      key={idx}
                      className="rounded-lg bg-moss-100 px-2 py-0.5 font-mono text-[11px] text-slate-700"
                    >
                      {factor}
                    </span>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-2xl border border-moss-200 bg-white p-5 shadow-sm lg:col-span-6">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-base font-semibold text-slate-900">
                Historical Hotspot Clusters
              </h2>
              <p className="text-xs text-slate-500">
                Radius: {hotspots?.cluster_radius_meters ?? 1000}m · Descriptive past records
              </p>
            </div>
            <Flame className="h-4 w-4 text-amber-600" aria-hidden="true" />
          </div>

          <div className="mt-4">
            {!hotspots?.hotspots || hotspots.hotspots.length === 0 ? (
              <EmptyState
                icon={Flame}
                title="No historical hotspot clusters"
                description="Verify incidents or enable 'Include unverified reports' to inspect spatial clusters."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="min-w-full divide-y divide-moss-100 text-left text-xs">
                  <thead>
                    <tr className="text-slate-500">
                      <th className="py-2 pr-3 font-semibold">Cluster</th>
                      <th className="py-2 pr-3 font-semibold">Corridor</th>
                      <th className="py-2 pr-3 font-semibold">Verified / Total</th>
                      <th className="py-2 pr-3 font-semibold">Collisions</th>
                      <th className="py-2 font-semibold">Center Coords</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-moss-100">
                    {hotspots.hotspots.map((cluster) => (
                      <tr key={cluster.cluster_id}>
                        <td className="py-2.5 pr-3 font-mono font-semibold text-slate-900">
                          #{cluster.cluster_id}
                        </td>
                        <td className="py-2.5 pr-3">
                          {cluster.nearest_road_segment_code || "Unassigned"}
                        </td>
                        <td className="py-2.5 pr-3 font-mono">
                          {cluster.verified_count} / {cluster.incident_count}
                        </td>
                        <td className="py-2.5 pr-3 font-mono text-rose-700">
                          {cluster.confirmed_collision_count}
                        </td>
                        <td className="py-2.5 font-mono text-[11px] text-slate-600">
                          {cluster.center_lat.toFixed(4)}, {cluster.center_lng.toFixed(4)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}
