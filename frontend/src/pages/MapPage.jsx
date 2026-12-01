import "leaflet/dist/leaflet.css";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import L from "leaflet";
import {
  Circle,
  CircleMarker,
  GeoJSON,
  MapContainer,
  Polyline,
  Popup,
  TileLayer,
  Tooltip,
  useMap,
} from "react-leaflet";
import { Camera, Filter, Globe2, Layers, MapPin, Moon, Navigation, Sun } from "lucide-react";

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
import {
  DisclaimerBanner,
  EmptyState,
  ErrorBanner,
  LoadingState,
} from "../components/common/StateNotice";
import {
  INCIDENT_TYPE_META,
  formatDateTime,
  formatPercent,
  formatSpeciesName,
  getRiskStyle,
} from "../utils/formatters";

export const BASEMAP_MODES = {
  standard: {
    id: "standard",
    label: "Standard Map",
    url: "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
    attribution:
      '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    licenseNote:
      "OpenStreetMap Standard tiles (ODbL, fair-use tile policy; bulk scraping prohibited).",
  },
  dark: {
    id: "dark",
    label: "Dark Night Map",
    url: "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png",
    attribution:
      '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="https://carto.com/attributions">CARTO</a>',
    licenseNote:
      "CARTO Dark Matter raster tiles (free for non-commercial/prototyping fair-use; attribution required; commercial use requires a CARTO license).",
  },
};

function FitBoundsHelper({ points, worldViewTrigger }) {
  const map = useMap();
  useEffect(() => {
    if (worldViewTrigger > 0) {
      map.setView?.([18, 12], 2);
      return;
    }
    if (!points || points.length === 0) return;
    const bounds = L.latLngBounds(points);
    if (bounds.isValid()) {
      map.fitBounds(bounds, { padding: [36, 36], maxZoom: 13 });
    }
  }, [map, points, worldViewTrigger]);
  return null;
}

export function MapPage({ onHealthUpdate, registerRefresh }) {
  const [searchParams] = useSearchParams();
  const requestedSegmentId = searchParams.get("segment");

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [segmentRisks, setSegmentRisks] = useState([]);
  const [rawSegments, setRawSegments] = useState([]);
  const [cameras, setCameras] = useState([]);
  const [incidents, setIncidents] = useState([]);
  const [incidentsTotal, setIncidentsTotal] = useState(0);
  const [detections, setDetections] = useState([]);
  const [hotspotsData, setHotspotsData] = useState(null);
  const [boundaries, setBoundaries] = useState(null);

  const [globalFilters, setGlobalFilters] = useState({ ...EMPTY_GLOBAL_FILTERS });
  const [worldViewTrigger, setWorldViewTrigger] = useState(0);
  const [basemapMode, setBasemapMode] = useState("standard");

  const [riskFilter, setRiskFilter] = useState("all");
  const [incidentTypeFilter, setIncidentTypeFilter] = useState("all");
  const [speciesFilter, setSpeciesFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [showBoundaries, setShowBoundaries] = useState(true);
  const [showHotspots, setShowHotspots] = useState(true);
  const [showCameras, setShowCameras] = useState(true);
  const [showDetections, setShowDetections] = useState(true);
  const [includeUnverifiedHotspots, setIncludeUnverifiedHotspots] = useState(false);

  const [selectedItem, setSelectedItem] = useState(null);

  const loadMapData = useCallback(async () => {
    setLoading(true);
    setError(null);
    const scopeParams = toGlobalApiParams(globalFilters);
    try {
      const [health, risks, segments, cams, incs, hotspots, dets, boundaryGeo] = await Promise.all([
        wildlinkApi.getHealth(),
        wildlinkApi.getRoadSegmentRisks(scopeParams),
        wildlinkApi.getRoadSegments(scopeParams),
        wildlinkApi.getCameras(),
        wildlinkApi.getIncidents({ limit: 200, ...scopeParams }),
        wildlinkApi.getAnalyticsHotspots({
          include_unverified: includeUnverifiedHotspots,
          ...scopeParams,
        }),
        wildlinkApi.getDetections?.({ limit: 100, ...scopeParams }).catch(() => null),
        wildlinkApi
          .getCountryBoundaries?.({
            continent_code: globalFilters.continent_code || undefined,
            country_code: globalFilters.country_code || undefined,
          })
          .catch(() => null),
      ]);
      onHealthUpdate?.(health);
      setSegmentRisks(risks || []);
      setRawSegments(segments || []);
      const visibleSegmentIds = new Set((segments || []).map((s) => s.id));
      const scopedCameras =
        Object.keys(scopeParams).length === 0
          ? cams || []
          : (cams || []).filter((c) => visibleSegmentIds.has(c.road_segment_id));
      setCameras(scopedCameras);
      setIncidents(incs?.items || []);
      setIncidentsTotal(incs?.total ?? 0);
      setHotspotsData(hotspots || null);
      setDetections(dets?.items || []);
      setBoundaries(boundaryGeo || null);
      if (requestedSegmentId) {
        const matchedRisk = (risks || []).find(
          (r) => String(r.road_segment_id) === String(requestedSegmentId)
        );
        const matchedRaw = (segments || []).find(
          (s) => String(s.id) === String(requestedSegmentId)
        );
        if (matchedRisk) {
          setSelectedItem({ kind: "segment", data: matchedRisk, raw: matchedRaw });
        }
      }
      setLoading(false);
    } catch (err) {
      onHealthUpdate?.(null);
      setError(err?.message || "Unable to load geospatial map data.");
      setLoading(false);
    }
  }, [includeUnverifiedHotspots, requestedSegmentId, globalFilters, onHealthUpdate]);

  useEffect(() => {
    loadMapData();
  }, [loadMapData]);

  useEffect(() => {
    registerRefresh?.(loadMapData);
  }, [registerRefresh, loadMapData]);

  const rawSegmentById = useMemo(() => {
    const map = new Map();
    rawSegments.forEach((seg) => map.set(seg.id, seg));
    return map;
  }, [rawSegments]);

  const speciesOptions = useMemo(() => {
    const set = new Set();
    incidents.forEach((inc) => {
      if (inc.species) set.add(inc.species);
    });
    return Array.from(set).sort();
  }, [incidents]);

  const filteredSegments = useMemo(() => {
    if (riskFilter === "all") return segmentRisks;
    return segmentRisks.filter((seg) => seg.risk_category === riskFilter);
  }, [segmentRisks, riskFilter]);

  const filteredIncidents = useMemo(() => {
    return incidents.filter((inc) => {
      if (incidentTypeFilter !== "all" && inc.incident_type !== incidentTypeFilter) {
        return false;
      }
      if (speciesFilter !== "all" && inc.species !== speciesFilter) {
        return false;
      }
      if (statusFilter !== "all" && inc.status !== statusFilter) {
        return false;
      }
      return true;
    });
  }, [incidents, incidentTypeFilter, speciesFilter, statusFilter]);

  const filteredDetections = useMemo(() => {
    return (detections || []).filter((det) => {
      if (det.latitude == null || det.longitude == null) return false;
      if (speciesFilter !== "all" && det.species !== speciesFilter) return false;
      return true;
    });
  }, [detections, speciesFilter]);

  const allPoints = useMemo(() => {
    const pts = [];
    filteredSegments.forEach((seg) => {
      (seg.geometry || []).forEach((pair) => {
        if (Array.isArray(pair) && pair.length >= 2) pts.push([pair[0], pair[1]]);
      });
    });
    filteredIncidents.forEach((inc) => pts.push([inc.latitude, inc.longitude]));
    if (showCameras) {
      cameras.forEach((cam) => pts.push([cam.latitude, cam.longitude]));
    }
    if (showDetections) {
      filteredDetections.forEach((det) => pts.push([det.latitude, det.longitude]));
    }
    if (pts.length === 0 && boundaries?.features?.length) {
      boundaries.features.forEach((feat) => {
        const bbox = feat?.properties?.bbox;
        if (Array.isArray(bbox) && bbox.length === 4) {
          pts.push([bbox[1], bbox[0]], [bbox[3], bbox[2]]);
        }
      });
    }
    return pts;
  }, [
    filteredSegments,
    filteredIncidents,
    cameras,
    showCameras,
    filteredDetections,
    showDetections,
    boundaries,
  ]);

  if (loading && segmentRisks.length === 0) {
    return <LoadingState message="Loading corridor geometries, stations, and hotspots..." />;
  }

  if (error && segmentRisks.length === 0) {
    return (
      <ErrorBanner title="Map Data Unavailable" message={error} onRetry={loadMapData} />
    );
  }

  const initialCenter = allPoints[0] || [0, 0];
  const activeBasemap = BASEMAP_MODES[basemapMode] || BASEMAP_MODES.standard;
  const isDarkMap = basemapMode === "dark";

  return (
    <div className="space-y-4">
      {error && <ErrorBanner title="Refresh Warning" message={error} onRetry={loadMapData} />}

      <DisclaimerBanner
        title="Global Geospatial Provenance & Boundaries"
        items={[
          boundaries
            ? `Country boundaries: ${boundaries.source_name} (${boundaries.source_license}) — ${boundaries.feature_count} countries/territories. Basemap: ${activeBasemap.licenseNote}`
            : `All map coordinates come strictly from backend records. Basemap: ${activeBasemap.licenseNote}`,
          "Seeded corridors and stations are synthetic development data. Regions without markers reflect zero ingested telemetry.",
          ...(incidentsTotal > incidents.length
            ? [
                `Displaying latest ${incidents.length} of ${incidentsTotal} stored incidents on map.`,
              ]
            : []),
        ]}
      />

      <GlobalFilterBar
        filters={globalFilters}
        onChange={(next) => {
          setGlobalFilters(next);
          setWorldViewTrigger(0);
        }}
        onReset={() => {
          setGlobalFilters({ ...EMPTY_GLOBAL_FILTERS });
          setWorldViewTrigger(0);
        }}
        title="Global Corridor, Country & Species Map Filters"
      />

      {/* Layer, Basemap & Local Attribute Filter Bar */}
      <section className="rounded-2xl border border-moss-200 bg-white p-3.5 shadow-sm">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-700">
            <Filter className="h-4 w-4 text-emerald-700" aria-hidden="true" />
            <span>Map Controls</span>
          </div>

          <button
            type="button"
            onClick={() => setWorldViewTrigger((n) => n + 1)}
            className="inline-flex items-center gap-1.5 rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-1.5 text-xs font-semibold text-emerald-800 transition hover:bg-emerald-100"
          >
            <Globe2 className="h-3.5 w-3.5" aria-hidden="true" />
            Zoom to World
          </button>

          <div
            role="group"
            aria-label="Map basemap mode toggle"
            className="inline-flex rounded-xl border border-moss-200 bg-moss-50 p-0.5 text-xs"
          >
            <button
              type="button"
              aria-pressed={basemapMode === "standard"}
              onClick={() => setBasemapMode("standard")}
              className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 font-semibold transition ${
                basemapMode === "standard"
                  ? "bg-white text-canopy-900 shadow-sm"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              <Sun className="h-3.5 w-3.5" aria-hidden="true" />
              Standard Map
            </button>
            <button
              type="button"
              aria-pressed={basemapMode === "dark"}
              onClick={() => setBasemapMode("dark")}
              className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 font-semibold transition ${
                basemapMode === "dark"
                  ? "bg-canopy-900 text-emerald-50 shadow-sm"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              <Moon className="h-3.5 w-3.5" aria-hidden="true" />
              Dark Night Map
            </button>
          </div>

          <select
            aria-label="Filter by risk category"
            value={riskFilter}
            onChange={(e) => setRiskFilter(e.target.value)}
            className="rounded-xl border border-moss-200 bg-moss-50 px-3 py-1.5 text-xs font-medium text-slate-800 focus:border-emerald-500 focus:outline-none"
          >
            <option value="all">All Risk Categories</option>
            <option value="Low">Low Risk</option>
            <option value="Moderate">Moderate Risk</option>
            <option value="High">High Risk</option>
            <option value="Critical">Critical Risk</option>
          </select>

          <select
            aria-label="Filter by incident type"
            value={incidentTypeFilter}
            onChange={(e) => setIncidentTypeFilter(e.target.value)}
            className="rounded-xl border border-moss-200 bg-moss-50 px-3 py-1.5 text-xs font-medium text-slate-800 focus:border-emerald-500 focus:outline-none"
          >
            <option value="all">All Incident Types</option>
            <option value="confirmed_collision">Confirmed Collision</option>
            <option value="wildlife_sighting">Wildlife Sighting</option>
            <option value="roadside_detection">Roadside Detection</option>
            <option value="unverified_community_report">Unverified Community Report</option>
          </select>

          <select
            aria-label="Filter by species"
            value={speciesFilter}
            onChange={(e) => setSpeciesFilter(e.target.value)}
            className="rounded-xl border border-moss-200 bg-moss-50 px-3 py-1.5 text-xs font-medium text-slate-800 focus:border-emerald-500 focus:outline-none"
          >
            <option value="all">All Species</option>
            {speciesOptions.map((sp) => (
              <option key={sp} value={sp}>
                {formatSpeciesName(sp)}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by verification status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-xl border border-moss-200 bg-moss-50 px-3 py-1.5 text-xs font-medium text-slate-800 focus:border-emerald-500 focus:outline-none"
          >
            <option value="all">All Verification Statuses</option>
            <option value="verified">Verified Only</option>
            <option value="submitted">Submitted (Unverified)</option>
            <option value="under_review">Under Review</option>
            <option value="rejected">Rejected</option>
          </select>

          <div className="ml-auto flex flex-wrap items-center gap-3 text-xs">
            <label className="inline-flex cursor-pointer items-center gap-1.5 font-medium text-slate-700">
              <input
                type="checkbox"
                checked={showBoundaries}
                onChange={(e) => setShowBoundaries(e.target.checked)}
                className="rounded border-moss-200 text-emerald-600 focus:ring-emerald-500"
              />
              Boundaries ({boundaries?.feature_count ?? 0})
            </label>
            <label className="inline-flex cursor-pointer items-center gap-1.5 font-medium text-slate-700">
              <input
                type="checkbox"
                checked={showCameras}
                onChange={(e) => setShowCameras(e.target.checked)}
                className="rounded border-moss-200 text-emerald-600 focus:ring-emerald-500"
              />
              Stations ({cameras.length})
            </label>
            <label className="inline-flex cursor-pointer items-center gap-1.5 font-medium text-slate-700">
              <input
                type="checkbox"
                checked={showDetections}
                onChange={(e) => setShowDetections(e.target.checked)}
                className="rounded border-moss-200 text-emerald-600 focus:ring-emerald-500"
              />
              Detections ({filteredDetections.length})
            </label>
            <label className="inline-flex cursor-pointer items-center gap-1.5 font-medium text-slate-700">
              <input
                type="checkbox"
                checked={showHotspots}
                onChange={(e) => setShowHotspots(e.target.checked)}
                className="rounded border-moss-200 text-emerald-600 focus:ring-emerald-500"
              />
              Hotspots ({hotspotsData?.hotspots?.length ?? 0})
            </label>
            <label className="inline-flex cursor-pointer items-center gap-1.5 font-medium text-slate-700">
              <input
                type="checkbox"
                checked={includeUnverifiedHotspots}
                onChange={(e) => setIncludeUnverifiedHotspots(e.target.checked)}
                className="rounded border-moss-200 text-emerald-600 focus:ring-emerald-500"
              />
              Include unverified in hotspots
            </label>
          </div>
        </div>
      </section>

      {/* Map + Details Split */}
      <section className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div
          data-testid="map-frame-container"
          data-basemap-mode={basemapMode}
          className={`min-w-0 overflow-hidden rounded-2xl border shadow-sm transition-colors lg:col-span-8 ${
            isDarkMap
              ? "border-canopy-700 bg-canopy-950 text-emerald-50"
              : "border-moss-200 bg-white text-slate-800"
          }`}
        >
          {filteredSegments.length === 0 && filteredIncidents.length === 0 && (
            <div className="border-b border-amber-200 bg-amber-50/90 px-4 py-2 text-xs text-amber-950">
              No road corridors or wildlife incidents match the selected global region/filter yet. Country boundary outlines remain visible for spatial inspection.
            </div>
          )}
          {allPoints.length === 0 ? (
            <div className="p-10">
              <EmptyState
                icon={MapPin}
                title="No geospatial records match current filters"
                description="Clear one or more filters to view monitored road corridors, boundaries, cameras, or incidents."
              />
            </div>
          ) : (
            <div className="h-[400px] w-full sm:h-[460px] xl:h-[520px]" data-testid="wildlife-leaflet-map">
              <MapContainer center={initialCenter} zoom={2} className="h-full w-full">
                <TileLayer
                  key={basemapMode}
                  attribution={activeBasemap.attribution}
                  url={activeBasemap.url}
                />
                <FitBoundsHelper points={allPoints} worldViewTrigger={worldViewTrigger} />

                {/* Natural Earth Country Boundaries */}
                {showBoundaries && boundaries?.features?.length > 0 && (
                  <GeoJSON
                    key={`geo-${basemapMode}-${globalFilters.continent_code}-${globalFilters.country_code}-${boundaries.feature_count}`}
                    data={boundaries}
                    style={(feature) => {
                      const props = feature?.properties || {};
                      const hasVerifiedOrCorridor =
                        props.road_segment_count > 0 || props.verified_incident_count > 0;
                      const hasAnyTelemetry =
                        hasVerifiedOrCorridor ||
                        props.unverified_incident_count > 0 ||
                        props.synthetic_incident_count > 0 ||
                        props.detection_count > 0;
                      if (hasVerifiedOrCorridor) {
                        return {
                          color: isDarkMap ? "#34D399" : "#059669",
                          weight: 1.5,
                          fillColor: "#10B981",
                          fillOpacity: isDarkMap ? 0.2 : 0.14,
                        };
                      }
                      if (hasAnyTelemetry) {
                        return {
                          color: isDarkMap ? "#FBBF24" : "#D97706",
                          weight: 1.4,
                          fillColor: "#F59E0B",
                          fillOpacity: isDarkMap ? 0.16 : 0.1,
                        };
                      }
                      return {
                        color: isDarkMap ? "#94A3B8" : "#64748B",
                        weight: 0.75,
                        fillColor: "#94A3B8",
                        fillOpacity: isDarkMap ? 0.06 : 0.03,
                      };
                    }}
                    onEachFeature={(feature, layer) => {
                      const props = feature?.properties || {};
                      layer.on({
                        click: () => setSelectedItem({ kind: "country", data: props }),
                      });
                    }}
                  />
                )}

                {/* Road Segments */}
                {filteredSegments.map((seg) => {
                  const style = getRiskStyle(seg.risk_category);
                  const rawMeta = rawSegmentById.get(seg.road_segment_id);
                  return (
                    <Polyline
                      key={`seg-${seg.road_segment_id}`}
                      positions={seg.geometry}
                      pathOptions={{ color: style.hex, weight: 6, opacity: 0.85 }}
                      eventHandlers={{
                        click: () =>
                          setSelectedItem({
                            kind: "segment",
                            data: seg,
                            raw: rawMeta,
                          }),
                      }}
                    >
                      <Tooltip sticky>
                        <div className="text-xs">
                          <strong>{seg.code}</strong> · {seg.risk_category} (
                          {formatPercent(seg.risk_score)})
                        </div>
                      </Tooltip>
                      <Popup>
                        <div className="space-y-1 text-xs">
                          <p className="font-semibold">
                            {seg.code} — {seg.name}
                          </p>
                          <p>Corridor: {seg.corridor_name}</p>
                          <p>
                            Risk: <strong>{seg.risk_category}</strong> ({formatPercent(seg.risk_score)})
                          </p>
                          <p className="text-[11px] text-slate-600">
                            {rawMeta?.is_synthetic ? "SYNTHETIC SEED SEGMENT" : "REAL SEGMENT"} ·{" "}
                            {seg.is_synthetic_model ? "Synthetic Risk Model" : "Real Model"}
                          </p>
                        </div>
                      </Popup>
                    </Polyline>
                  );
                })}

                {/* Geolocated Detections */}
                {showDetections &&
                  filteredDetections.map((det) => (
                    <CircleMarker
                      key={`det-${det.id}`}
                      center={[det.latitude, det.longitude]}
                      radius={5}
                      pathOptions={{
                        color: "#FFFFFF",
                        weight: 1.5,
                        fillColor: "#0284C7",
                        fillOpacity: 0.9,
                      }}
                      eventHandlers={{
                        click: () => setSelectedItem({ kind: "detection", data: det }),
                      }}
                    >
                      <Popup>
                        <div className="space-y-1 text-xs">
                          <p className="font-semibold">
                            Detection #{det.id}: {formatSpeciesName(det.species)} ({det.animal_count})
                          </p>
                          <p>
                            {det.is_synthetic ? "SYNTHETIC SEED" : "UPLOAD/REPORT"} ·{" "}
                            {det.confidence != null ? formatPercent(det.confidence) : "Manual"}
                          </p>
                        </div>
                      </Popup>
                    </CircleMarker>
                  ))}

                {/* Historical Hotspot Clusters */}
                {showHotspots &&
                  (hotspotsData?.hotspots || []).map((cluster) => (
                    <Circle
                      key={`hotspot-${cluster.cluster_id}`}
                      center={[cluster.center_lat, cluster.center_lng]}
                      radius={cluster.radius_meters}
                      pathOptions={{
                        color: "#B45309",
                        fillColor: "#F59E0B",
                        fillOpacity: 0.16,
                        dashArray: "6 4",
                        weight: 1.5,
                      }}
                      eventHandlers={{
                        click: () => setSelectedItem({ kind: "hotspot", data: cluster }),
                      }}
                    >
                      <Popup>
                        <div className="space-y-1 text-xs">
                          <p className="font-semibold">
                            Historical Hotspot #{cluster.cluster_id}
                          </p>
                          <p>
                            Verified: {cluster.verified_count} / Total: {cluster.incident_count}
                          </p>
                          <p>Collisions: {cluster.confirmed_collision_count}</p>
                          <p className="text-[11px] text-amber-800">{cluster.hotspot_note}</p>
                        </div>
                      </Popup>
                    </Circle>
                  ))}

                {/* Camera / Reporting Stations */}
                {showCameras &&
                  cameras.map((cam) => (
                    <CircleMarker
                      key={`cam-${cam.id}`}
                      center={[cam.latitude, cam.longitude]}
                      radius={6}
                      pathOptions={{
                        color: "#0F172A",
                        fillColor: cam.status === "active" ? "#10B981" : "#94A3B8",
                        fillOpacity: 0.9,
                        weight: 2,
                      }}
                      eventHandlers={{
                        click: () => setSelectedItem({ kind: "camera", data: cam }),
                      }}
                    >
                      <Popup>
                        <div className="space-y-1 text-xs">
                          <p className="font-semibold">
                            {cam.camera_code} — {cam.name}
                          </p>
                          <p>
                            Mode: {cam.capture_mode} · Status: {cam.status}
                          </p>
                          <p className="text-[11px] text-slate-600">
                            {cam.is_synthetic ? "SYNTHETIC STATION" : "FIELD STATION"}
                          </p>
                        </div>
                      </Popup>
                    </CircleMarker>
                  ))}

                {/* Wildlife Incidents */}
                {filteredIncidents.map((inc) => {
                  const typeMeta = INCIDENT_TYPE_META[inc.incident_type] || {
                    color: "#D97706",
                    label: inc.incident_type,
                  };
                  return (
                    <CircleMarker
                      key={`inc-${inc.id}`}
                      center={[inc.latitude, inc.longitude]}
                      radius={inc.status === "verified" ? 8 : 6}
                      pathOptions={{
                        color: inc.status === "verified" ? "#FFFFFF" : "#1E293B",
                        fillColor: typeMeta.color,
                        fillOpacity: inc.status === "rejected" ? 0.35 : 0.9,
                        weight: 2,
                      }}
                      eventHandlers={{
                        click: () => setSelectedItem({ kind: "incident", data: inc }),
                      }}
                    >
                      <Popup>
                        <div className="space-y-1 text-xs">
                          <p className="font-semibold">
                            Incident #{inc.id} · {formatSpeciesName(inc.species)}
                          </p>
                          <p>
                            {typeMeta.label} ({inc.status})
                          </p>
                          <p>{formatDateTime(inc.incident_at)}</p>
                          <p className="text-[11px] text-slate-600">
                            {inc.is_synthetic ? "SYNTHETIC RECORD" : "REPORTED RECORD"}
                          </p>
                        </div>
                      </Popup>
                    </CircleMarker>
                  );
                })}
              </MapContainer>
            </div>
          )}

          {/* Legend */}
          <div
            className={`flex flex-wrap items-center gap-x-4 gap-y-2 border-t px-4 py-2.5 text-xs transition-colors ${
              isDarkMap
                ? "border-canopy-700 bg-canopy-900/95 text-emerald-100"
                : "border-moss-200 bg-moss-50/70 text-slate-700"
            }`}
          >
            <span
              className={`inline-flex items-center gap-1.5 font-semibold ${
                isDarkMap ? "text-white" : "text-slate-900"
              }`}
            >
              <Layers className="h-3.5 w-3.5 text-emerald-500" aria-hidden="true" />
              Legend:
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-5 rounded-full bg-emerald-600" /> Low Risk Corridor
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-5 rounded-full bg-amber-600" /> Moderate
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-5 rounded-full bg-orange-600" /> High
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2.5 w-5 rounded-full bg-rose-600" /> Critical
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-3 w-3 rounded-full border-2 border-white bg-sky-600" /> Detection
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-3 w-3 rounded-full border-2 border-slate-900 bg-emerald-400" />{" "}
              Station
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-3 w-3 rounded-full border border-dashed border-amber-500 bg-amber-400/30" />{" "}
              Historical Hotspot
            </span>
          </div>
        </div>

        {/* Right Detail Panel */}
        <div className="min-w-0 rounded-2xl border border-moss-200 bg-white p-4 shadow-sm sm:p-5 lg:col-span-4">
          <div className="flex items-center gap-2 border-b border-moss-100 pb-3">
            <Navigation className="h-4 w-4 text-emerald-700" aria-hidden="true" />
            <h2 className="text-sm font-semibold text-slate-900">Selected Feature Details</h2>
          </div>

          {!selectedItem ? (
            <div className="mt-5">
              <EmptyState
                icon={MapPin}
                title="Click any country, corridor, hotspot, station, detection, or incident"
                description="Inspect coordinates, ISO country coverage, risk contributing factors, verification status, and synthetic vs. real provenance here."
              />
            </div>
          ) : selectedItem.kind === "country" ? (
            <div className="mt-4 space-y-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-sm font-bold text-slate-900">
                  {selectedItem.data.name}
                </span>
                <span className="rounded-lg bg-moss-100 px-2 py-0.5 font-mono font-semibold text-canopy-900">
                  {selectedItem.data.iso_alpha3}
                  {selectedItem.data.iso_alpha2 ? ` / ${selectedItem.data.iso_alpha2}` : ""}
                </span>
              </div>
              <p className="text-slate-600">
                Continent: {selectedItem.data.continent_name} ({selectedItem.data.continent_code})
                {selectedItem.data.subregion ? ` · ${selectedItem.data.subregion}` : ""}
              </p>
              <div className="grid grid-cols-2 gap-2 rounded-xl bg-moss-50 p-3">
                <div>
                  <span className="text-slate-500">Corridors</span>
                  <p className="font-mono font-semibold text-slate-900">
                    {selectedItem.data.road_segment_count}
                  </p>
                </div>
                <div>
                  <span className="text-slate-500">Verified Incidents</span>
                  <p className="font-mono font-semibold text-emerald-700">
                    {selectedItem.data.verified_incident_count}
                  </p>
                </div>
                <div>
                  <span className="text-slate-500">Unverified Reports</span>
                  <p className="font-mono font-semibold text-amber-700">
                    {selectedItem.data.unverified_incident_count}
                  </p>
                </div>
                <div>
                  <span className="text-slate-500">Detections</span>
                  <p className="font-mono font-semibold text-slate-900">
                    {selectedItem.data.detection_count}
                  </p>
                </div>
              </div>
              <p className="text-[11px] text-slate-500">
                Boundary Source: {selectedItem.data.source_name} ({selectedItem.data.source_license})
              </p>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() =>
                    setGlobalFilters((prev) => ({
                      ...prev,
                      continent_code: selectedItem.data.continent_code || "",
                      country_code: selectedItem.data.iso_alpha3 || "",
                      admin_region: "",
                      district_name: "",
                      park_name: "",
                      corridor_name: "",
                    }))
                  }
                  className="rounded-xl bg-canopy-900 px-3 py-1.5 font-semibold text-white transition hover:bg-canopy-800"
                >
                  Filter to Country
                </button>
              </div>
            </div>
          ) : selectedItem.kind === "detection" ? (
            <div className="mt-4 space-y-3 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-sm font-bold text-slate-900">
                  Detection #{selectedItem.data.id}
                </span>
                <DataProvenanceBadge
                  isSynthetic={selectedItem.data.is_synthetic}
                  label={selectedItem.data.is_synthetic ? "SYNTHETIC" : "DETECTION"}
                />
              </div>
              <p className="font-semibold text-slate-800">
                {formatSpeciesName(selectedItem.data.species)} × {selectedItem.data.animal_count}
              </p>
              <p className="text-slate-600">
                Confidence:{" "}
                {selectedItem.data.confidence != null
                  ? formatPercent(selectedItem.data.confidence)
                  : "Manual"}
              </p>
              <p className="font-mono text-[11px] text-slate-600">
                {selectedItem.data.latitude.toFixed(5)}, {selectedItem.data.longitude.toFixed(5)}
              </p>
              <p className="text-slate-600">
                Observed: {formatDateTime(selectedItem.data.observed_at)}
              </p>
            </div>
          ) : selectedItem.kind === "segment" ? (
            <div className="mt-4 space-y-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono text-sm font-bold text-slate-900">
                  {selectedItem.data.code}
                </span>
                <RiskBadge level={selectedItem.data.risk_category} />
              </div>
              <p className="font-semibold text-slate-800">{selectedItem.data.name}</p>
              <p className="text-slate-600">Corridor: {selectedItem.data.corridor_name}</p>
              <div className="flex flex-wrap gap-1.5">
                <DataProvenanceBadge
                  isSynthetic={selectedItem.raw?.is_synthetic ?? true}
                  label={selectedItem.raw?.is_synthetic ? "SYNTHETIC SEGMENT" : "REAL SEGMENT"}
                />
                <DataProvenanceBadge
                  isSynthetic={selectedItem.data.is_synthetic_model}
                  label={selectedItem.data.model_version}
                />
              </div>
              <div className="grid grid-cols-2 gap-2 rounded-xl bg-moss-50 p-3">
                <div>
                  <span className="text-slate-500">Risk Score</span>
                  <p className="font-mono font-semibold text-slate-900">
                    {formatPercent(selectedItem.data.risk_score)}
                  </p>
                </div>
                <div>
                  <span className="text-slate-500">Speed Limit</span>
                  <p className="font-mono font-semibold text-slate-900">
                    {selectedItem.data.speed_limit_kmh} km/h
                  </p>
                </div>
                <div>
                  <span className="text-slate-500">Habitat</span>
                  <p className="font-medium text-slate-800">{selectedItem.data.habitat_type}</p>
                </div>
                <div>
                  <span className="text-slate-500">Hist. Incidents</span>
                  <p className="font-mono font-semibold text-slate-900">
                    {selectedItem.data.historical_incident_count}
                  </p>
                </div>
              </div>
              <div>
                <p className="font-semibold text-slate-800">Contributing Factors</p>
                <ul className="mt-1 list-disc space-y-1 pl-4 text-slate-600">
                  {(selectedItem.data.contributing_factors || []).map((f, idx) => (
                    <li key={idx}>{f}</li>
                  ))}
                </ul>
              </div>
            </div>
          ) : selectedItem.kind === "incident" ? (
            <div className="mt-4 space-y-3 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-sm font-bold text-slate-900">
                  Incident #{selectedItem.data.id}
                </span>
                <IncidentStatusBadge status={selectedItem.data.status} />
              </div>
              <div className="flex flex-wrap gap-1.5">
                <IncidentTypeBadge type={selectedItem.data.incident_type} />
                <DataProvenanceBadge
                  isSynthetic={selectedItem.data.is_synthetic}
                  label={selectedItem.data.is_synthetic ? "SYNTHETIC" : "REAL REPORT"}
                />
              </div>
              <p className="font-semibold text-slate-800">
                {formatSpeciesName(selectedItem.data.species)} × {selectedItem.data.animal_count}
              </p>
              <p className="font-mono text-[11px] text-slate-600">
                Coords: {selectedItem.data.latitude.toFixed(5)},{" "}
                {selectedItem.data.longitude.toFixed(5)}
              </p>
              <p className="text-slate-600">
                Observed: {formatDateTime(selectedItem.data.incident_at)}
              </p>
              {selectedItem.data.description && (
                <p className="rounded-xl bg-moss-50 p-3 text-slate-700">
                  {selectedItem.data.description}
                </p>
              )}
            </div>
          ) : selectedItem.kind === "camera" ? (
            <div className="mt-4 space-y-3 text-xs">
              <div className="flex items-center gap-2">
                <Camera className="h-4 w-4 text-emerald-700" aria-hidden="true" />
                <span className="font-mono text-sm font-bold text-slate-900">
                  {selectedItem.data.camera_code}
                </span>
              </div>
              <p className="font-semibold text-slate-800">{selectedItem.data.name}</p>
              <DataProvenanceBadge
                isSynthetic={selectedItem.data.is_synthetic}
                label={selectedItem.data.is_synthetic ? "SYNTHETIC STATION" : "FIELD STATION"}
              />
              <p className="text-slate-600">
                Mode: {selectedItem.data.capture_mode} · Status: {selectedItem.data.status}
              </p>
              <p className="font-mono text-[11px] text-slate-600">
                {selectedItem.data.latitude.toFixed(5)}, {selectedItem.data.longitude.toFixed(5)}
              </p>
              {selectedItem.data.notes && (
                <p className="rounded-xl bg-moss-50 p-3 text-slate-700">
                  {selectedItem.data.notes}
                </p>
              )}
            </div>
          ) : (
            <div className="mt-4 space-y-3 text-xs">
              <span className="font-mono text-sm font-bold text-slate-900">
                Historical Hotspot #{selectedItem.data.cluster_id}
              </span>
              <DataProvenanceBadge
                isSynthetic={selectedItem.data.contains_synthetic_data}
                label={
                  selectedItem.data.contains_synthetic_data
                    ? "CONTAINS SYNTHETIC DATA"
                    : "VERIFIED HISTORICAL CLUSTER"
                }
              />
              <p className="text-slate-600">
                Nearest Corridor: {selectedItem.data.nearest_road_segment_code || "Unassigned"}
              </p>
              <p className="text-slate-600">
                Incidents: {selectedItem.data.incident_count} ({selectedItem.data.verified_count}{" "}
                verified, {selectedItem.data.confirmed_collision_count} confirmed collisions)
              </p>
              <p className="rounded-xl border border-amber-200 bg-amber-50 p-3 text-amber-900">
                {selectedItem.data.hotspot_note}
              </p>
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
