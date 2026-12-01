import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { wildlinkApi } from "../api/client";
import { AppLayout } from "../components/layout/AppLayout";
import { AnalyticsPage } from "../pages/AnalyticsPage";
import { DashboardPage } from "../pages/DashboardPage";
import { DetectionLabPage } from "../pages/DetectionLabPage";
import { IncidentsPage } from "../pages/IncidentsPage";
import { MapPage } from "../pages/MapPage";
import { PreventionPage } from "../pages/PreventionPage";

// Mock react-leaflet cleanly for jsdom while preserving markers, polylines, popups & click handlers
vi.mock("react-leaflet", () => ({
  MapContainer: ({ children }) => <div data-testid="mock-leaflet-map">{children}</div>,
  TileLayer: ({ url, attribution }) => (
    <div data-testid="mock-tile-layer" data-url={url} data-attribution={attribution} />
  ),
  GeoJSON: () => <div data-testid="mock-geojson-layer" />,
  useMap: () => ({ fitBounds: vi.fn(), setView: vi.fn() }),
  Polyline: ({ children, eventHandlers }) => (
    <div data-testid="map-polyline" onClick={() => eventHandlers?.click?.()}>
      {children}
    </div>
  ),
  Circle: ({ children, eventHandlers }) => (
    <div data-testid="map-hotspot" onClick={() => eventHandlers?.click?.()}>
      {children}
    </div>
  ),
  CircleMarker: ({ children, eventHandlers }) => (
    <div data-testid="map-marker" onClick={() => eventHandlers?.click?.()}>
      {children}
    </div>
  ),
  Tooltip: ({ children }) => <span>{children}</span>,
  Popup: ({ children }) => <div>{children}</div>,
}));

const MOCK_HEALTH = {
  status: "ok",
  app_name: "WILDLINK AI API",
  version: "0.1.0",
  database: "connected",
  timestamp: "2026-11-30T07:00:00Z",
};

const MOCK_SEGMENTS = [
  {
    id: 1,
    code: "WL-SEG-01",
    name: "Mudumalai Forest Highway KM 10-14",
    corridor_name: "Nilgiri Biosphere Elephant Corridor",
    start_lat: 11.5842,
    start_lng: 76.5418,
    end_lat: 11.6015,
    end_lng: 76.5634,
    geometry: [
      [11.5842, 76.5418],
      [11.6015, 76.5634],
    ],
    speed_limit_kmh: 50,
    habitat_type: "tropical_dry_deciduous",
    baseline_risk_level: "high",
    historical_incident_count: 14,
    is_synthetic: true,
    data_source: "synthetic_dev_seed",
    created_at: "2026-11-28T10:00:00Z",
  },
];

const MOCK_SEGMENT_RISKS = [
  {
    road_segment_id: 1,
    code: "WL-SEG-01",
    name: "Mudumalai Forest Highway KM 10-14",
    corridor_name: "Nilgiri Biosphere Elephant Corridor",
    geometry: [
      [11.5842, 76.5418],
      [11.6015, 76.5634],
    ],
    speed_limit_kmh: 50,
    habitat_type: "tropical_dry_deciduous",
    baseline_risk_level: "high",
    historical_incident_count: 14,
    prediction_id: 1,
    risk_score: 0.86,
    risk_category: "Critical",
    contributing_factors: ["high_historical_corridor_incidents (14)"],
    model_version: "rf_risk_v1.0_synthetic",
    data_source: "synthetic_dev_risk_dataset_v1",
    is_synthetic_model: true,
    prediction_limitations: ["Synthetic model only."],
    prediction_source: "stored_prediction",
    predicted_at: "2026-11-28T10:00:00Z",
  },
];

const MOCK_CAMERAS = [
  {
    id: 1,
    camera_code: "CAM-WL-01",
    name: "Mudumalai North Checkpost Camera",
    road_segment_id: 1,
    latitude: 11.5901,
    longitude: 76.5492,
    capture_mode: "image_upload",
    status: "active",
    notes: "Synthetic station",
    is_synthetic: true,
    data_source: "synthetic_dev_seed",
    created_at: "2026-11-28T10:00:00Z",
  },
];

const MOCK_INCIDENT = {
  id: 10,
  road_segment_id: 1,
  incident_type: "unverified_community_report",
  status: "submitted",
  species: "elephant",
  animal_count: 2,
  incident_at: "2026-11-29T18:00:00Z",
  latitude: 11.5901,
  longitude: 76.5492,
  description: "Two elephants near crossing",
  evidence_references: ["cam_01.jpg"],
  reporter_name: "Driver A",
  reporter_role: "community",
  is_flagged_duplicate: false,
  possible_duplicate_of_id: null,
  duplicate_flag_reason: null,
  reviewed_by: null,
  review_notes: null,
  reviewed_at: null,
  counted_in_history: false,
  is_synthetic: false,
  data_source: "manual_incident_report",
  created_at: "2026-11-29T18:05:00Z",
  updated_at: "2026-11-29T18:05:00Z",
};

const MOCK_SUMMARY = {
  total_incidents: 1,
  real_incidents: 1,
  synthetic_incidents: 0,
  flagged_duplicates: 0,
  status_breakdown: { submitted: 1, under_review: 0, verified: 0, rejected: 0 },
  incident_type_breakdown: {
    confirmed_collision: 0,
    wildlife_sighting: 0,
    roadside_detection: 0,
    unverified_community_report: 1,
  },
  road_segment_counts: [],
  species_distribution: [
    {
      species: "elephant",
      incident_count: 1,
      total_animals: 2,
      verified_count: 0,
      confirmed_collision_count: 0,
    },
  ],
  top_hotspots: [],
  recent_trends: [],
  limitations: ["Historical hotspot clusters summarize past reported coordinates and do NOT prove future collision risk."],
};

const MOCK_HOTSPOTS = {
  include_unverified: false,
  include_synthetic: true,
  cluster_radius_meters: 1000,
  segment_counts: [],
  hotspots: [
    {
      cluster_id: 1,
      center_lat: 11.5901,
      center_lng: 76.5492,
      radius_meters: 1000,
      incident_count: 1,
      verified_count: 1,
      confirmed_collision_count: 0,
      species_breakdown: { elephant: 1 },
      nearest_road_segment_id: 1,
      nearest_road_segment_code: "WL-SEG-01",
      contains_synthetic_data: false,
      hotspot_note: "Historical cluster of reported locations; reflects past records only.",
    },
  ],
  limitations: ["Historical hotspot clusters summarize past reported coordinates."],
};

const MOCK_TRENDS = {
  granularity: "day",
  include_unverified: false,
  include_synthetic: true,
  trends: [
    {
      period: "2026-11-29",
      total_incidents: 1,
      verified_incidents: 1,
      confirmed_collisions: 0,
      sightings_and_detections: 1,
    },
  ],
  time_of_day_distribution: { dawn: 0, day: 0, dusk: 1, night: 0 },
  species_distribution: MOCK_SUMMARY.species_distribution,
  limitations: ["Historical trends only."],
};

const MOCK_DETECTIONS = {
  total: 1,
  limit: 10,
  offset: 0,
  items: [
    {
      id: 1,
      source_type: "image_upload",
      camera_id: 1,
      road_segment_id: 1,
      species: "elephant",
      animal_count: 2,
      confidence: 0.91,
      bbox: [[10, 20, 100, 120]],
      image_filename: "seed.jpg",
      latitude: 11.5901,
      longitude: 76.5492,
      notes: "Sample",
      reported_by: "seed_loader",
      observed_at: "2026-11-20T18:15:00Z",
      is_synthetic: true,
      data_source: "synthetic_dev_seed",
      created_at: "2026-11-20T18:15:00Z",
    },
  ],
};

function setupDefaultApiMocks() {
  vi.spyOn(wildlinkApi, "getHealth").mockResolvedValue(MOCK_HEALTH);
  vi.spyOn(wildlinkApi, "getCameras").mockResolvedValue(MOCK_CAMERAS);
  vi.spyOn(wildlinkApi, "getRoadSegments").mockResolvedValue(MOCK_SEGMENTS);
  vi.spyOn(wildlinkApi, "getRoadSegmentRisks").mockResolvedValue(MOCK_SEGMENT_RISKS);
  vi.spyOn(wildlinkApi, "getAnalyticsSummary").mockResolvedValue(MOCK_SUMMARY);
  vi.spyOn(wildlinkApi, "getAnalyticsHotspots").mockResolvedValue(MOCK_HOTSPOTS);
  vi.spyOn(wildlinkApi, "getAnalyticsTrends").mockResolvedValue(MOCK_TRENDS);
  vi.spyOn(wildlinkApi, "getDetections").mockResolvedValue(MOCK_DETECTIONS);
  vi.spyOn(wildlinkApi, "getIncidents").mockResolvedValue({
    total: 1,
    limit: 10,
    offset: 0,
    items: [MOCK_INCIDENT],
  });
  vi.spyOn(wildlinkApi, "getPreventionSummary").mockResolvedValue({
    total_recommendations: 1,
    segments_with_recommendations: 1,
    verified_evidence_backed_count: 1,
    synthetic_or_model_only_count: 0,
    unverified_only_count: 0,
    insufficient_evidence_count: 0,
    pending_human_review_count: 1,
    priority_breakdown: { Low: 0, Moderate: 0, High: 1, Critical: 0 },
    status_breakdown: { proposed: 1, under_review: 0, approved: 0, implemented: 0, dismissed: 0 },
    category_breakdown: { traffic_calming: 1 },
    evidence_tier_breakdown: {
      verified_historical: 1,
      mixed_verified_and_model: 0,
      unverified_reports_only: 0,
      synthetic_or_model_only: 0,
      insufficient_evidence: 0,
    },
    limitations: ["Decision-support assessments requiring human review."],
  });
  vi.spyOn(wildlinkApi, "getGlobalCoverage").mockResolvedValue({
    total_reference_countries: 175,
    countries_with_corridors: 1,
    countries_with_real_verified_incidents: 0,
    countries_with_unverified_reports: 1,
    countries_with_detections: 1,
    countries_synthetic_only: 1,
    continents_with_corridors: 1,
    total_road_segments: 1,
    synthetic_road_segments: 1,
    real_road_segments: 0,
    verified_real_incidents: 0,
    unverified_real_reports: 1,
    synthetic_incidents: 0,
    total_detections: 1,
    boundary_source_name: "Natural Earth 1:110m Admin 0 Countries",
    boundary_source_license: "Public Domain (Natural Earth)",
    coverage_limitations: ["Synthetic development corridors only."],
  });
  vi.spyOn(wildlinkApi, "getContinents").mockResolvedValue([
    {
      continent_code: "AS",
      name: "Asia",
      country_count: 47,
      countries_with_corridors: 1,
      countries_with_verified_incidents: 0,
      road_segment_count: 1,
      verified_incident_count: 0,
      unverified_incident_count: 1,
      synthetic_incident_count: 0,
      detection_count: 1,
    },
  ]);
  vi.spyOn(wildlinkApi, "getCascadingFilters").mockResolvedValue({
    continents: [
      { code: "AS", name: "Asia" },
      { code: "AF", name: "Africa" },
    ],
    countries: [
      { iso_alpha3: "IND", iso_alpha2: "IN", name: "India", continent_code: "AS", has_telemetry: true },
    ],
    admin_regions: [{ name: "Tamil Nadu / Karnataka / Kerala" }],
    districts: [{ name: "Nilgiris" }],
    parks: [{ name: "Nilgiri Biosphere Reserve" }],
    corridors: [
      { id: 1, code: "WL-SEG-01", corridor_name: "Nilgiri Biosphere Elephant Corridor", segment_name: "Mudumalai", country_code: "IND" },
    ],
    species: [
      { species_code: "elephant", common_name: "Asian / African Elephant", continents: ["AS", "AF"], yolo_coco_supported: true, observed_in_db: true },
    ],
  });
  vi.spyOn(wildlinkApi, "getCountryBoundaries").mockResolvedValue({
    type: "FeatureCollection",
    source_name: "Natural Earth 1:110m Admin 0 Countries",
    source_url: "https://example.org/ne",
    source_license: "Public Domain (Natural Earth)",
    limitations: [],
    feature_count: 1,
    features: [
      {
        type: "Feature",
        properties: {
          iso_alpha3: "IND",
          iso_alpha2: "IN",
          name: "India",
          continent_code: "AS",
          continent_name: "Asia",
          bbox: [68.1, 7.9, 97.4, 35.5],
          road_segment_count: 1,
          verified_incident_count: 0,
          unverified_incident_count: 1,
          synthetic_incident_count: 0,
          detection_count: 1,
          source_name: "Natural Earth 1:110m Admin 0 Countries",
          source_license: "Public Domain (Natural Earth)",
        },
        geometry: { type: "Polygon", coordinates: [[[76, 11], [77, 11], [77, 12], [76, 12], [76, 11]]] },
      },
    ],
  });
  vi.spyOn(wildlinkApi, "getSpeciesCatalogue").mockResolvedValue({
    total: 2,
    active_yolo_model: "Standard COCO YOLOv8n (yolov8n.pt)",
    yolo_coco_supported_count: 1,
    items: [
      {
        species_code: "elephant",
        common_name: "Asian / African Elephant",
        scientific_name: "Elephas maximus / Loxodonta africana",
        continents: ["AS", "AF"],
        example_regions: ["India", "Kenya"],
        hazard_weight: 0.95,
        size_group: "megafauna",
        yolo_coco_supported: true,
        yolo_class_alias: "elephant",
        detection_notes: "Supported by baseline COCO YOLOv8n.",
      },
      {
        species_code: "kangaroo",
        common_name: "Red / Eastern Grey Kangaroo",
        scientific_name: "Osphranter rufus",
        continents: ["OC"],
        example_regions: ["Australia"],
        hazard_weight: 0.7,
        size_group: "medium_large_marsupial",
        yolo_coco_supported: false,
        yolo_class_alias: null,
        detection_notes: "Not in COCO YOLOv8n.",
      },
    ],
    limitations: ["COCO only detects 10 general classes."],
  });
  vi.spyOn(wildlinkApi, "getDatasetSources").mockResolvedValue([
    {
      id: 1,
      source_key: "natural_earth_admin0",
      source_name: "Natural Earth 1:110m Admin 0 Countries",
      category: "boundaries",
      source_url: "https://example.org",
      license_name: "Public Domain (Natural Earth)",
      coverage_scope: "Global",
      verification_policy: "spatial_reference_only",
      provenance_notes: "Bundled Natural Earth countries.",
      limitations: "1:110m scale overview only.",
      connector_status: "active_bundled",
      last_retrieved_at: "2026-11-30T07:00:00Z",
      record_count: 175,
    },
  ]);
  vi.spyOn(wildlinkApi, "getPreventionRecommendations").mockResolvedValue({
    total: 1,
    limit: 10,
    offset: 0,
    items: [
      {
        id: 101,
        road_segment_id: 1,
        road_segment_code: "WL-SEG-01",
        road_segment_name: "Mudumalai Forest Highway KM 10-14",
        intervention_code: "speed_management_assessment",
        category: "traffic_calming",
        title: "Speed Management & Calming Assessment",
        description: "Assess speed limits and calming measures.",
        reason: "2 verified collisions along 50 km/h corridor.",
        supporting_evidence: {
          evidence_tier: "verified_historical",
          verified_real_collisions: 2,
          verified_real_sightings: 0,
          real_detections: 0,
          unverified_reports: 0,
          latest_risk_score: 0.86,
          observed_species: ["elephant"],
        },
        priority: "High",
        suggested_next_action: "Review posted speed limits with traffic authorities.",
        limitations: ["Speed changes depend on compliance."],
        requires_human_review: true,
        evidence_tier: "verified_historical",
        is_synthetic_basis: false,
        status: "proposed",
        reviewed_by: null,
        review_notes: null,
        reviewed_at: null,
        analysis_runs: 1,
        last_analyzed_at: "2026-11-30T07:00:00Z",
        created_at: "2026-11-30T07:00:00Z",
        updated_at: "2026-11-30T07:00:00Z",
      },
    ],
  });
}

describe("WILDLINK AI Module 5 Frontend", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    setupDefaultApiMocks();
  });

  it("renders Dashboard with real API data and synthetic dataset notice, and navigates pages", async () => {
    render(
      <MemoryRouter initialEntries={["/"]}>
        <AppLayout title="WILDLINK AI" subtitle="Test" health={MOCK_HEALTH}>
          <Routes>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/map" element={<MapPage />} />
            <Route path="/analytics" element={<AnalyticsPage />} />
          </Routes>
        </AppLayout>
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText("Synthetic Development Dataset Notice")).toBeInTheDocument();
    });
    expect(screen.getByText("WL-SEG-01")).toBeInTheDocument();
    expect(screen.getByText("Total Incidents")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("link", { name: /Interactive Map/i }));
    await waitFor(() => {
      expect(screen.getByTestId("wildlife-leaflet-map")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByTestId("map-polyline"));
    expect(screen.getByText("Mudumalai Forest Highway KM 10-14")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("link", { name: /Analytics/i }));
    await waitFor(() => {
      expect(
        screen.getByText("Historical Analytics vs. Validated Future Predictions")
      ).toBeInTheDocument();
    });
  });

  it("uploads an image in Detection Lab and surfaces detection, risk, alert, and YOLO errors", async () => {
    const uploadSpy = vi.spyOn(wildlinkApi, "uploadDetectionImage").mockResolvedValue({
      image_filename: "uuid123.jpg",
      image_width: 640,
      image_height: 480,
      camera_id: 1,
      road_segment_id: 1,
      confidence_threshold: 0.35,
      total_animals_detected: 1,
      detected_objects: [
        {
          raw_class_name: "elephant",
          mapped_species: "elephant",
          confidence: 0.92,
          bbox: [50, 60, 300, 400],
          is_supported_class: true,
        },
      ],
      stored_detection_ids: [2],
      ignored_non_animal_classes: [],
      unsupported_classes_seen: [],
      model_name: "yolov8n.pt",
      model_type: "ultralytics_yolo",
      supported_classes: ["elephant", "bear"],
      detection_limitations: ["COCO only"],
      risk_assessment: {
        prediction_id: 5,
        road_segment_id: 1,
        road_segment_code: "WL-SEG-01",
        road_segment_name: "Mudumalai Forest Highway KM 10-14",
        risk_score: 0.88,
        risk_category: "Critical",
        contributing_factors: ["high_impact_species_present (elephant)"],
        model_version: "rf_risk_v1.0_synthetic",
        data_source: "synthetic_dev_risk_dataset_v1",
        is_synthetic_model: true,
        prediction_limitations: ["Synthetic model"],
        missing_or_defaulted_inputs: [],
        predicted_at: "2026-11-30T07:00:00Z",
      },
      risk_integration_note: "Integrated elephant detection.",
      generated_alert: {
        alert_id: 2,
        severity: "critical",
        title: "[AUTOMATED DETECTION ALERT] elephant sighted",
        message: "NOT a verified collision incident.",
        status: "active",
        is_verified_collision_incident: false,
        created_at: "2026-11-30T07:00:00Z",
      },
      message: "Detected 1 animal instance(s).",
    });

    render(
      <MemoryRouter>
        <DetectionLabPage />
      </MemoryRouter>
    );

    const fileInput = screen.getByLabelText("Select wildlife image file");
    const file = new File(["img-bytes"], "elephant.jpg", { type: "image/jpeg" });
    fireEvent.change(fileInput, { target: { files: [file] } });

    fireEvent.click(screen.getByRole("button", { name: /Analyze Image/i }));

    await waitFor(() => {
      expect(uploadSpy).toHaveBeenCalledTimes(1);
      expect(screen.getByText("Detection Summary")).toBeInTheDocument();
    });
    expect(screen.getByText("[AUTOMATED DETECTION ALERT] elephant sighted")).toBeInTheDocument();
    expect(screen.getByLabelText("YOLO bounding boxes")).toBeInTheDocument();

    // Test client-side file type validation and honest error rendering when YOLO is unavailable
    const badFile = new File(["not-image"], "malware.exe", {
      type: "application/octet-stream",
    });
    fireEvent.change(fileInput, { target: { files: [badFile] } });
    expect(
      screen.getByText(/Unsupported file extension/i)
    ).toBeInTheDocument();

    fireEvent.change(fileInput, { target: { files: [file] } });
    uploadSpy.mockRejectedValueOnce(new Error("YOLO weights file not found"));
    fireEvent.click(screen.getByRole("button", { name: /Analyze Image/i }));
    await waitFor(() => {
      expect(screen.getByText("YOLO weights file not found")).toBeInTheDocument();
    });
  });

  it("supports manual incident submission with duplicate warning and review workflow", async () => {
    const createSpy = vi.spyOn(wildlinkApi, "createIncident").mockResolvedValue({
      incident: {
        ...MOCK_INCIDENT,
        id: 11,
        is_flagged_duplicate: true,
        possible_duplicate_of_id: 10,
        duplicate_flag_reason: "Within 120m of #10",
      },
      duplicate_warning: "Possible duplicate of incident #10",
      message: "Wildlife incident report submitted with status 'submitted' awaiting review.",
    });

    const reviewSpy = vi.spyOn(wildlinkApi, "reviewIncident").mockResolvedValue({
      incident: {
        ...MOCK_INCIDENT,
        status: "verified",
        reviewed_by: "Ranger Supervisor",
      },
      risk_update: MOCK_SEGMENT_RISKS[0],
      risk_integration_note: "Verified report integrated into Module 2 risk estimation.",
    });

    render(
      <MemoryRouter>
        <IncidentsPage />
      </MemoryRouter>
    );

    await waitFor(() => {
      expect(screen.getByText(/#10 · Elephant/i)).toBeInTheDocument();
    });

    // Submit a new manual incident
    fireEvent.click(screen.getByRole("button", { name: /Report Incident/i }));
    fireEvent.change(screen.getByPlaceholderText("e.g. 11.5901"), {
      target: { value: "11.5902" },
    });
    fireEvent.change(screen.getByPlaceholderText("e.g. 76.5492"), {
      target: { value: "76.5493" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Submit Report/i }));

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledTimes(1);
      expect(screen.getByText(/Possible duplicate of incident #10/i)).toBeInTheDocument();
    });

    // Ensure duplicate state stays visible and selecting incident supports review workflow
    fireEvent.change(screen.getByPlaceholderText("e.g. Ranger Supervisor"), {
      target: { value: "Ranger Supervisor" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Submit Review Decision/i }));

    await waitFor(() => {
      expect(reviewSpy).toHaveBeenCalledTimes(1);
      expect(
        screen.getByText("Verified report integrated into Module 2 risk estimation.")
      ).toBeInTheDocument();
    });
  });

  it("handles API HTTP errors and network failures cleanly via wildlinkApi", async () => {
    vi.restoreAllMocks();
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "Road segment not found." }), {
          status: 404,
          headers: { "Content-Type": "application/json" },
        })
      )
      .mockRejectedValueOnce(new TypeError("Failed to fetch"));

    await expect(wildlinkApi.getIncident(999)).rejects.toMatchObject({
      name: "ApiError",
      status: 404,
      message: "Road segment not found.",
    });

    await expect(wildlinkApi.getHealth()).rejects.toMatchObject({
      name: "ApiError",
      status: 0,
    });

    fetchSpy.mockRestore();
  });

  it("navigates to Prevention Intel, runs corridor analysis, inspects evidence, and updates status", async () => {
    const analyzeSpy = vi
      .spyOn(wildlinkApi, "analyzePreventionForSegment")
      .mockResolvedValue({
        road_segment_id: 1,
        road_segment_code: "WL-SEG-01",
        road_segment_name: "Mudumalai Forest Highway KM 10-14",
        evidence_summary: { evidence_tier: "verified_historical" },
        created_count: 0,
        updated_count: 1,
        skipped_dismissed_count: 0,
        recommendations: [],
        limitations: ["Requires human review."],
      });

    const statusSpy = vi
      .spyOn(wildlinkApi, "updatePreventionStatus")
      .mockResolvedValue({
        id: 101,
        road_segment_id: 1,
        road_segment_code: "WL-SEG-01",
        road_segment_name: "Mudumalai Forest Highway KM 10-14",
        intervention_code: "speed_management_assessment",
        category: "traffic_calming",
        title: "Speed Management & Calming Assessment",
        description: "Assess speed limits and calming measures.",
        reason: "2 verified collisions along 50 km/h corridor.",
        supporting_evidence: { verified_real_collisions: 2 },
        priority: "High",
        suggested_next_action: "Review posted speed limits with traffic authorities.",
        limitations: ["Speed changes depend on compliance."],
        requires_human_review: true,
        evidence_tier: "verified_historical",
        is_synthetic_basis: false,
        status: "approved",
        reviewed_by: "Wildlife Engineer",
        review_notes: "Approved for traffic study",
        reviewed_at: "2026-11-30T08:00:00Z",
        analysis_runs: 1,
        last_analyzed_at: "2026-11-30T07:00:00Z",
        created_at: "2026-11-30T07:00:00Z",
        updated_at: "2026-11-30T08:00:00Z",
      });

    render(
      <MemoryRouter initialEntries={["/"]}>
        <AppLayout title="WILDLINK AI" subtitle="Test" health={MOCK_HEALTH}>
          <Routes>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/prevention" element={<PreventionPage />} />
          </Routes>
        </AppLayout>
      </MemoryRouter>
    );

    fireEvent.click(screen.getByRole("link", { name: /Prevention Intel/i }));
    await waitFor(() => {
      expect(
        screen.getByText("Speed Management & Calming Assessment")
      ).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Analyze Corridor/i }));
    await waitFor(() => {
      expect(analyzeSpy).toHaveBeenCalledWith(1);
    });

    fireEvent.click(screen.getByText("Speed Management & Calming Assessment"));
    expect(screen.getByText("Suggested Next Action")).toBeInTheDocument();

    fireEvent.change(screen.getByPlaceholderText("e.g. Wildlife Engineer"), {
      target: { value: "Wildlife Engineer" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: /Update Recommendation Status/i })
    );

    await waitFor(() => {
      expect(statusSpy).toHaveBeenCalledTimes(1);
      expect(
        screen.getByText("Recommendation #101 updated to 'approved'.")
      ).toBeInTheDocument();
    });
  });

  it("renders global coverage metrics, cascading filters, Natural Earth map boundaries, and species catalogue", async () => {
    render(
      <MemoryRouter initialEntries={["/"]}>
        <AppLayout title="WILDLINK AI" subtitle="Global" health={MOCK_HEALTH}>
          <Routes>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/map" element={<MapPage />} />
            <Route path="/detections" element={<DetectionLabPage />} />
          </Routes>
        </AppLayout>
      </MemoryRouter>
    );

    // Dashboard displays Global Coverage & registered lawful sources
    await waitFor(() => {
      expect(screen.getByText(/Global Coverage & Data Provenance/i)).toBeInTheDocument();
      expect(screen.getByText(/1 \/ 175 Countries with Corridors/i)).toBeInTheDocument();
    });

    // Cascading filter resets country when continent changes
    const continentSelect = screen.getByLabelText("Global Continent Filter");
    fireEvent.change(continentSelect, { target: { value: "AS" } });
    await waitFor(() => {
      expect(wildlinkApi.getRoadSegments).toHaveBeenCalledWith(
        expect.objectContaining({ continent_code: "AS" })
      );
    });

    // Global Map shows Natural Earth GeoJSON layer and Zoom to World control
    fireEvent.click(screen.getByRole("link", { name: /Interactive Map/i }));
    await waitFor(() => {
      expect(screen.getByTestId("mock-geojson-layer")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: /Zoom to World/i })).toBeInTheDocument();
    });

    // Detection Lab displays global species catalogue with honest COCO vs Custom labels
    fireEvent.click(screen.getByRole("link", { name: /Detection Lab/i }));
    await waitFor(() => {
      expect(screen.getByText(/Global Regional Species Catalogue/i)).toBeInTheDocument();
      expect(screen.getByText("Red / Eastern Grey Kangaroo")).toBeInTheDocument();
      expect(screen.getByText("Custom Needed")).toBeInTheDocument();
    });
  });

  it("supports collapsible GlobalFilterBar with active summary chips, scoped Dark Night Map mode, and responsive layout", async () => {
    const { container } = render(
      <MemoryRouter initialEntries={["/map"]}>
        <AppLayout title="WILDLINK AI" subtitle="Map" health={MOCK_HEALTH}>
          <Routes>
            <Route path="/map" element={<MapPage />} />
          </Routes>
        </AppLayout>
      </MemoryRouter>
    );

    // Wait for MapPage to render with default Standard Map basemap
    await waitFor(() => {
      expect(screen.getByTestId("mock-tile-layer")).toHaveAttribute(
        "data-url",
        "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
      );
      expect(screen.getByTestId("map-frame-container")).toHaveAttribute(
        "data-basemap-mode",
        "standard"
      );
    });

    // Responsive overflow protection & mobile menu trigger remain intact
    expect(container.firstChild.className).toContain("overflow-x-hidden");
    expect(screen.getByLabelText("Open navigation menu")).toBeInTheDocument();

    // Select a continent filter and collapse the GlobalFilterBar
    fireEvent.change(screen.getByLabelText("Global Continent Filter"), {
      target: { value: "AS" },
    });

    const toggleBtn = screen.getByRole("button", { name: /Collapse global filters/i });
    expect(toggleBtn).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(toggleBtn);

    await waitFor(() => {
      const expandBtn = screen.getByRole("button", { name: /Expand global filters/i });
      expect(expandBtn).toHaveAttribute("aria-expanded", "false");
      const summary = screen.getByTestId("collapsed-filter-summary");
      expect(summary).toHaveTextContent(/Continent:\s*Asia/i);
    });

    // Reset Filters works directly from the collapsed state
    fireEvent.click(screen.getByRole("button", { name: /Reset Filters/i }));
    await waitFor(() => {
      expect(screen.getByTestId("collapsed-filter-summary")).toHaveTextContent(
        /Showing global data across all continents/i
      );
    });

    // Toggle Dark Night Map mode and confirm layers & boundaries remain functional without altering app chrome
    fireEvent.click(screen.getByRole("button", { name: /Dark Night Map/i }));
    await waitFor(() => {
      expect(screen.getByTestId("map-frame-container")).toHaveAttribute(
        "data-basemap-mode",
        "dark"
      );
      expect(screen.getByTestId("mock-tile-layer")).toHaveAttribute(
        "data-url",
        "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png"
      );
      expect(screen.getByTestId("mock-geojson-layer")).toBeInTheDocument();
      expect(screen.getByTestId("map-polyline")).toBeInTheDocument();
      expect(screen.getByTestId("map-hotspot")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: /Standard Map/i })).toHaveAttribute(
        "aria-pressed",
        "false"
      );
      expect(screen.getByRole("button", { name: /Dark Night Map/i })).toHaveAttribute(
        "aria-pressed",
        "true"
      );
    });
  });

  it("displays multi-stage wildlife identifications, optional face boxes, uncertain warnings, multiple animals, and illustration notice", async () => {
    const uploadSpy = vi.spyOn(wildlinkApi, "uploadDetectionImage").mockResolvedValue({
      image_filename: "savanna_multi.jpg",
      image_width: 1280,
      image_height: 720,
      camera_id: null,
      road_segment_id: null,
      confidence_threshold: 0.35,
      total_animals_detected: 2,
      detected_objects: [
        {
          raw_class_name: "animal",
          mapped_species: "tiger",
          confidence: 0.91,
          bbox: [100, 120, 480, 560],
          is_supported_class: true,
          display_species_name: "Tiger (Panthera tigris)",
          scientific_name: "Panthera tigris",
          localization_confidence: 0.87,
          species_confidence: 0.91,
          identification_status: "identified",
          face_bbox: [180, 140, 290, 260],
          top_candidates: [
            {
              species_code: "tiger",
              display_name: "Tiger",
              scientific_name: "Panthera tigris",
              confidence: 0.91,
            },
          ],
          uncertainty_reason: null,
          is_illustration: false,
          quality_warnings: [],
        },
        {
          raw_class_name: "animal",
          mapped_species: "unknown",
          confidence: 0.24,
          bbox: [620, 200, 910, 520],
          is_supported_class: false,
          display_species_name: "Unknown species — insufficient visual evidence",
          scientific_name: null,
          localization_confidence: 0.72,
          species_confidence: 0.24,
          identification_status: "unknown_insufficient_evidence",
          face_bbox: null,
          top_candidates: [
            {
              species_code: "leopard",
              display_name: "Leopard",
              scientific_name: "Panthera pardus",
              confidence: 0.24,
            },
          ],
          uncertainty_reason: "Motion blur degrades diagnostic coat/horn features",
          is_illustration: true,
          quality_warnings: ["severely blurry"],
        },
      ],
      stored_detection_ids: [],
      ignored_non_animal_classes: ["person", "vehicle"],
      unsupported_classes_seen: [],
      model_name: "google/speciesnet-v4.0.2a-always-crop",
      model_type: "megadetector+speciesnet",
      stage1_model_name: "MDV6-yolov10-c.pt",
      stage2_model_name: "google/speciesnet-v4.0.2a-always-crop",
      model_version: "multistage_megadetector_speciesnet_v1",
      pipeline_stage_summary:
        "Stage 1 (MDV6-yolov10-c.pt) -> Stage 2 (google/speciesnet-v4.0.2a-always-crop)",
      is_illustration_detected: true,
      illustration_confidence: 0.78,
      image_quality: {
        blur_score: 21.5,
        blur_label: "severely_blurry",
        brightness_mean: 88.2,
        lighting_label: "normal",
        is_illustration_heuristic: true,
        quality_warnings: ["Severe image blur detected; visual confidence is degraded."],
      },
      supported_classes: ["tiger", "leopard", "lion", "elephant", "deer"],
      detection_limitations: ["Excluded artwork from incidents."],
      risk_assessment: null,
      risk_integration_note: "Skipped due to illustration detection.",
      generated_alert: null,
      message: "Detected 2 animal instance(s).",
    });

    render(
      <MemoryRouter>
        <DetectionLabPage />
      </MemoryRouter>
    );

    const fileInput = screen.getByLabelText("Select wildlife image file");
    fireEvent.change(fileInput, {
      target: { files: [new File(["img"], "savanna.jpg", { type: "image/jpeg" })] },
    });
    fireEvent.click(screen.getByRole("button", { name: /Analyze Image/i }));

    await waitFor(() => {
      expect(uploadSpy).toHaveBeenCalledTimes(1);
      expect(screen.getByText("2 animal(s)")).toBeInTheDocument();
    });

    expect(screen.getByText(/Illustration \/ Artwork Detected/i)).toBeInTheDocument();
    expect(screen.getByText("Tiger (Panthera tigris)")).toBeInTheDocument();
    expect(
      screen.getByText("Unknown species — insufficient visual evidence")
    ).toBeInTheDocument();
    expect(screen.getByText(/Motion blur degrades diagnostic coat\/horn features/i)).toBeInTheDocument();
    expect(screen.getByTestId("animal-face-bbox")).toBeInTheDocument();

    // Unchecking "Show Face Regions" hides the SVG face box cleanly
    fireEvent.click(screen.getByLabelText(/Show Face Regions/i));
    expect(screen.queryByTestId("animal-face-bbox")).not.toBeInTheDocument();
  });
});
