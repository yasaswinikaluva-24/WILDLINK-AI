# WILDLINK AI — Frontend (Module 5)

Interactive React + Vite + Tailwind CSS + Leaflet + Recharts frontend for **WILDLINK AI**.

## Prerequisites
- Node.js 18+ (verified on Node.js v24.21.0)
- Running WILDLINK AI FastAPI backend (Modules 1–4) on `http://127.0.0.1:8000`

## Setup & Configuration

```powershell
cd frontend
npm install
copy .env.example .env
```

Environment variables:
- `VITE_API_BASE_URL` — Backend API base URL (e.g. `http://127.0.0.1:8000`). Leave blank in development to use the Vite dev proxy (`/api` and `/health`).

## Running Locally

```powershell
cd frontend
npm run dev
```

Open `http://127.0.0.1:5173`.

## Pages Implemented
1. **Dashboard (`/`):** Live KPI cards, synthetic dataset transparency banner, road segment risk overview, verified incident trends, historical hotspots, recent incidents, and recent detections.
2. **Interactive Wildlife Map (`/map`):** Leaflet map displaying risk-colored road corridors, camera/reporting stations, incident pins, historical hotspot radius circles, filters (risk category, incident type, species, verification status), and click-to-inspect details.
3. **Detection Lab (`/detections`):** Drag-and-drop image upload connected to `POST /api/v1/detections/upload`, image preview with SVG bounding boxes, confidence/risk/alert feedback, and recent detection history.
4. **Incident Management (`/incidents`):** Search, filters, pagination, manual incident submission form, edit form, duplicate warning indicators, and authorized status review workflow (`submitted`, `under_review`, `verified`, `rejected`).
5. **Analytics (`/analytics`):** Recharts visualizations for historical trends, species distribution, incident statuses, dawn/day/dusk/night patterns, road-segment risk scores, contributing factors, and historical hotspots.
6. **Prevention Intelligence (`/prevention`):** Evidence-based wildlife collision prevention recommendations, priority & evidence-tier summaries, corridor analysis trigger (`POST /api/v1/prevention/analyze/{road_segment_id}`), filters, search, detail view, and human-review status updates.

## Building & Testing

```powershell
cd frontend
npm test
npm run build
```
