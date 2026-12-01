/** Reusable fetch-based API client for the WILDLINK AI FastAPI backend. */

const RAW_BASE_URL = import.meta.env.VITE_API_BASE_URL || "";
export const API_BASE_URL = RAW_BASE_URL.replace(/\/+$/, "");

export class ApiError extends Error {
  constructor(message, status = 0, details = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.details = details;
  }
}

function buildUrl(path, params = {}) {
  const base = API_BASE_URL ? `${API_BASE_URL}${path}` : path;
  const search = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") {
      search.append(key, String(value));
    }
  });
  const query = search.toString();
  return query ? `${base}?${query}` : base;
}

async function request(path, { method = "GET", params, body, isFormData = false, signal } = {}) {
  const url = buildUrl(path, params);
  const headers = {};
  let payload = body;

  if (body !== undefined && !isFormData) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch(url, {
      method,
      headers,
      body: payload,
      signal,
    });
  } catch (err) {
    throw new ApiError(
      `Network error reaching WILDLINK API (${err?.message || "connection failed"}). Check that the FastAPI server is running.`,
      0,
      err
    );
  }

  let parsed = null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    try {
      parsed = await response.json();
    } catch {
      parsed = null;
    }
  } else {
    const text = await response.text().catch(() => "");
    parsed = text ? { detail: text } : null;
  }

  if (!response.ok) {
    let message = `API request failed with status ${response.status}.`;
    if (parsed && typeof parsed.detail === "string") {
      message = parsed.detail;
    } else if (parsed && Array.isArray(parsed.detail)) {
      message = parsed.detail
        .map((item) => `${(item.loc || []).join(".")}: ${item.msg}`)
        .join("; ");
    }
    throw new ApiError(message, response.status, parsed);
  }

  return parsed;
}

export const wildlinkApi = {
  getHealth: (signal) => request("/health", { signal }),
  getCameras: (params, signal) => request("/api/v1/cameras", { params, signal }),
  getRoadSegments: (params, signal) => request("/api/v1/road-segments", { params, signal }),
  getRoadSegmentRisks: (params, signal) =>
    request("/api/v1/risk/road-segments", { params, signal }),
  predictRisk: (body) => request("/api/v1/risk/predict", { method: "POST", body }),

  uploadDetectionImage: (formData) =>
    request("/api/v1/detections/upload", {
      method: "POST",
      body: formData,
      isFormData: true,
    }),
  getDetections: (params, signal) => request("/api/v1/detections", { params, signal }),

  getIncidents: (params, signal) => request("/api/v1/incidents", { params, signal }),
  getIncident: (id, signal) => request(`/api/v1/incidents/${id}`, { signal }),
  createIncident: (body) => request("/api/v1/incidents", { method: "POST", body }),
  updateIncident: (id, body) => request(`/api/v1/incidents/${id}`, { method: "PATCH", body }),
  reviewIncident: (id, body) =>
    request(`/api/v1/incidents/${id}/review`, { method: "POST", body }),

  getAnalyticsSummary: (params, signal) =>
    request("/api/v1/analytics/summary", { params, signal }),
  getAnalyticsHotspots: (params, signal) =>
    request("/api/v1/analytics/hotspots", { params, signal }),
  getAnalyticsTrends: (params, signal) =>
    request("/api/v1/analytics/trends", { params, signal }),

  getPreventionRecommendations: (params, signal) =>
    request("/api/v1/prevention/recommendations", { params, signal }),
  getPreventionRecommendation: (id, signal) =>
    request(`/api/v1/prevention/recommendations/${id}`, { signal }),
  analyzePreventionForSegment: (roadSegmentId) =>
    request(`/api/v1/prevention/analyze/${roadSegmentId}`, { method: "POST" }),
  updatePreventionStatus: (id, body) =>
    request(`/api/v1/prevention/recommendations/${id}/status`, {
      method: "PATCH",
      body,
    }),
  getPreventionSummary: (params, signal) =>
    request("/api/v1/prevention/summary", { params, signal }),

  getContinents: (signal) => request("/api/v1/geography/continents", { signal }),
  getCountries: (params, signal) => request("/api/v1/geography/countries", { params, signal }),
  getRegions: (params, signal) => request("/api/v1/geography/regions", { params, signal }),
  getCascadingFilters: (params, signal) =>
    request("/api/v1/geography/filters", { params, signal }),
  getGlobalCoverage: (signal) => request("/api/v1/geography/coverage", { signal }),
  getCountryBoundaries: (params, signal) =>
    request("/api/v1/geography/boundaries", { params, signal }),
  getSpeciesCatalogue: (params, signal) => request("/api/v1/species", { params, signal }),
  getDatasetSources: (signal) => request("/api/v1/integrations/sources", { signal }),
  importIncidentDataset: (body) =>
    request("/api/v1/integrations/incidents/import", { method: "POST", body }),
};
