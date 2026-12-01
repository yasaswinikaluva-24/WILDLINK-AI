<div align="center">

# WILDLINK AI

### Global Wildlife Road-Safety Intelligence & Corridor Prevention Platform

[![Live Website](https://img.shields.io/badge/Live_Website-Vercel-0F766E?style=for-the-badge&logo=vercel&logoColor=white)](https://wildlink-ai-frontend.vercel.app)
[![Backend API](https://img.shields.io/badge/Backend_API-Render-1E293B?style=for-the-badge&logo=render&logoColor=white)](https://wildlink-ai-api.onrender.com)
[![GitHub Repository](https://img.shields.io/badge/GitHub-yasaswinikaluva--24%2FWILDLINK--AI-064E3B?style=for-the-badge&logo=github&logoColor=white)](https://github.com/yasaswinikaluva-24/WILDLINK-AI)

[![React](https://img.shields.io/badge/Frontend-React_18_%2B_Vite-15803D?style=flat-square&logo=react)](https://react.dev/)
[![FastAPI](https://img.shields.io/badge/Backend-FastAPI_%2B_SQLAlchemy_2-047857?style=flat-square&logo=fastapi)](https://fastapi.tiangolo.com/)
[![PostgreSQL](https://img.shields.io/badge/Production_DB-PostgreSQL_(psycopg_v3)-336791?style=flat-square&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Docker](https://img.shields.io/badge/Container-Docker-2496ED?style=flat-square&logo=docker&logoColor=white)](https://www.docker.com/)

</div>

---

## Live Demo & Important Links

| Resource | URL | Current Runtime Notes |
| :--- | :--- | :--- |
| **Live Website (Frontend SPA)** | https://wildlink-ai-frontend.vercel.app | React + Vite SPA hosted on Vercel with SPA route rewrites and offline-bundled typography |
| **Backend API (Production)** | https://wildlink-ai-api.onrender.com | FastAPI Docker service on Render (`GET /health`, interactive docs at `/docs`) |
| **GitHub Repository** | https://github.com/yasaswinikaluva-24/WILDLINK-AI | Full source code across frontend, backend API, AI modules, Docker, and test suites |

> [!IMPORTANT]
> **Production AI Inference & Data Transparency Notice:**
> - **AI Detection Disabled in Free Cloud Tier:** On the hosted Render Free tier (`512 MB RAM`), automated image detection is intentionally **disabled** (`AI_DETECTION_ENABLED=false`, `DETECTOR_PIPELINE_MODE=api_only`) to prevent Out-Of-Memory crashes. Uploading images to `POST /api/v1/detections/upload` in this free deployment returns a structured `HTTP 503` notice, while all core APIs (Dashboard, Interactive Map, Global Geography & Boundaries, Incident Reporting & Review, Risk Estimation, Prevention Intelligence, and Analytics) operate normally. Full multi-stage MegaDetector v6 + Google SpeciesNet v4.0.2a inference runs locally when external model weights are present or on a **2 GB+ RAM** host.
> - **Data Provenance Separation:** WILDLINK AI strictly separates **verified real incident records**, **unverified community reports**, **AI image detections**, and **synthetic development/demo records**. Baseline corridor risk scores come from a synthetic-trained `RandomForestClassifier` (`rf_risk_v1.0_synthetic`), not validated historical crash datasets.

---

## Project Introduction

**WILDLINK AI** is a full-stack conservation and road-safety decision-support platform designed to help wildlife rangers, highway engineers, transport authorities, and conservation researchers monitor wildlife–vehicle collision corridors, review field incident reports, estimate situational corridor risk, and prioritize engineering mitigation interventions across any country worldwide.

Built across eight progressive engineering modules plus a Global Geographic Expansion, Multi-Stage Wildlife AI Detection Lab, and Responsive UI Polish layer, the platform pairs a conservation-focused React/Leaflet dashboard with a PostgreSQL-ready FastAPI backend and S3-compatible upload storage.

---

## Problem Statement

Wildlife–vehicle collisions fragment sensitive habitats, cause preventable biodiversity loss (affecting megafauna, carnivores, ungulates, and regional fauna), and create severe road-safety hazards for motorists. Traditional monitoring workflows often suffer from three gaps:

1. **Fragmented, Region-Locked Data:** Existing tools frequently hardcode a single country or regional hierarchy, making cross-border corridor planning and global reporting brittle.
2. **Blurred Data Provenance:** Mixing unverified community sightings, synthetic demonstration baselines, AI camera outputs, and ranger-verified collision records undermines operational trust and skews hotspot analytics.
3. **Unreliable Single-Stage Wildlife Vision Models:** Generic COCO detectors (such as standard YOLOv8n) support only 10 animal classes and routinely mislabel unsupported regional species—for instance, classifying tigers or leopards as domestic dogs—creating false alerts or misleading ecological logs.

---

## Objectives

- Provide a **globally extensible spatial hierarchy** supporting every continent, ISO country boundary, and diverse national administrative structures (with or without sub-national districts).
- Maintain **strict provenance boundaries** separating verified incidents, unverified field submissions, AI detections, and synthetic development records across all metrics and charts.
- Pair **human-in-the-loop incident review** and duplicate spatial/temporal detection with rule-based prevention recommendation tracking (`proposed` → `under_review` → `approved` → `implemented`).
- Upgrade wildlife image analysis to a **safety-gated multi-stage localization and taxonomic identification pipeline** locally, while providing a **crash-proof `api_only` cloud fallback** within strict 512 MB free-tier memory constraints.
- Deliver an accessible, low-friction conservation UI featuring bundled offline fonts, collapsible global cascading filters, and an optional **Dark Night Map** monitoring mode.

---

## Key Features

- **Conservation Operations Dashboard:** Displays active station counts, verified vs. pending/duplicate incident KPIs, global telemetry coverage across continents, registered external connector provenance, corridor risk tables, historical hotspots, and recent detections.
- **Interactive Wildlife Risk Map:** Built on Leaflet with **Natural Earth 1:110m Admin 0 country boundaries (`174` polygons served locally from GeoJSON)**, risk-colored corridor polylines (`Low`, `Moderate`, `High`, `Critical`), monitoring stations, verified vs. unverified incident filters, clustered historical hotspots, `"Zoom to World"` view reset, and a scoped **Standard / Dark Night Map** basemap toggle.
- **Collapsible Cascading Global Filter Bar:** Filters telemetry across Continent, ISO Country, Admin Region, District/County, Park/Reserve, Corridor, Species, and Date range—with an accessible collapse toggle showing active filter summary pills while keeping data provenance banners visible.
- **Incident Management & Review Workflow:** Supports manual coordinate/corridor reporting, automatic spatiotemporal duplicate flagging (`500m` / `120 min` configurable window), and audited human review transitions (`submitted` → `under_review` → `verified` / `rejected`) that trigger corridor risk re-estimation upon verification.
- **Situational Risk Scoring (Module 2):** Computes explainable corridor risk scores and top contributing factors using a checksum-verified Scikit-learn `RandomForestClassifier` (`artifacts/risk_model.joblib`, trained on synthetic development data for baseline estimation).
- **Prevention Intelligence:** Analyzes verified evidence vs. synthetic baselines per corridor, enforces minimum-evidence guardrails before recommending mitigation measures (e.g., wildlife underpasses, thermal speed-warning signage, fencing, canopy bridges), and tracks human approval statuses.
- **Multi-Stage AI Detection Lab (Local / 2 GB+ Runtime):** Separates animal localization (MegaDetector v6 Compact) from taxonomic classification (Google SpeciesNet v4.0.2a), evaluates blur/low-light/empty frames and illustration signatures, abstains cleanly with `"Unknown species — insufficient visual evidence"`, and prevents artwork or AI outputs from creating verified collision incidents.

---

## System Architecture

```text
┌────────────────────────────────────────────────────────────────────────────┐
│                   Vercel Frontend SPA (React + Vite + Tailwind)            │
│   Pages: Dashboard · Interactive Map · Detection Lab · Incidents ·         │
│          Analytics · Prevention Intelligence                               │
│   Typography: Self-hosted @fontsource/inter & @fontsource/jetbrains-mono   │
└───────────────────────────────────────┬────────────────────────────────────┘
                                        │ HTTPS JSON / Multipart (CORS Scoped)
                                        ▼
┌────────────────────────────────────────────────────────────────────────────┐
│               Render Docker Backend (FastAPI + Uvicorn, 0.0.0.0:$PORT)     │
│                                                                            │
│  ┌──────────────────────────────────┐   ┌───────────────────────────────┐  │
│  │ Core REST & Geospatial Engines   │   │ Wildlife Detection Gate       │  │
│  │ • Global Geography + Boundaries  │   │ • Production Free (512 MB):   │  │
│  │ • Incident Review + Deduplication│   │   api_only -> HTTP 503 safe   │  │
│  │ • Prevention Recommendations     │   │   fallback (no PyTorch/cv2)   │  │
│  │ • RandomForest Risk Scoring      │   │ • Local / 2 GB+ Host:         │  │
│  │   (artifacts/risk_model.joblib)  │   │   Stage 1: MDV6-yolov10-c.pt  │  │
│  └────────────────┬─────────────────┘   │   Stage 2: SpeciesNet v4.0.2a │  │
│                   │                     └───────────────┬───────────────┘  │
└───────────────────┼─────────────────────────────────────┼──────────────────┘
                    ▼                                     ▼
   ┌─────────────────────────────────┐     ┌─────────────────────────────────┐
   │ Persistent Database             │     │ Object / External Model Storage │
   │ • Prod: PostgreSQL (psycopg v3) │     │ • Uploads: S3 / Cloudflare R2   │
   │ • Dev:  SQLite (wildlink.db)    │     │ • Weights: External Volume/Disk │
   └─────────────────────────────────┘     └─────────────────────────────────┘
```

---

## Technology Stack

| Layer | Technologies Used |
| :--- | :--- |
| **Frontend** | React `18.3`, Vite `5.4`, React Router `6`, Tailwind CSS `3.4`, Leaflet & React-Leaflet `4.2`, Recharts `2.13`, Lucide Icons, `@fontsource/inter`, `@fontsource/jetbrains-mono` |
| **Backend API** | Python `3.11+`, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy `2.0`, `python-multipart`, `python-dotenv`, Pillow |
| **Database & Storage** | SQLite (local development), PostgreSQL via `psycopg[binary]` (production), `boto3` (S3 / Cloudflare R2 / Supabase Storage adapter) |
| **Risk ML Engine** | `scikit-learn`, `numpy`, `scipy`, `joblib` (`RandomForestClassifier` with SHA-256 artifact metadata verification) |
| **Vision AI Pipeline** *(Local / 2 GB+)* | Ultralytics (`MDV6-yolov10-c.pt` Stage 1 localizer; optional `YOLOE`), PyTorch + `onnx2torch` (`Google SpeciesNet v4.0.2a`), OpenCV (`cv2` lazy-loaded; NumPy fallback), optional `open-clip-torch` (`BioCLIP`) |
| **Testing & Infrastructure** | `pytest`, `httpx`, Vitest (`jsdom`, `@testing-library/react`), Docker (`python:3.11-slim`), Render Blueprint (`render.yaml`), Vercel (`vercel.json`) |

---

## Global Geographic Coverage Design

WILDLINK AI models geographic context globally without forcing rigid country-specific administrative templates:

- **Adaptive Hierarchy (`geographic_regions`):** Supports `World → Continent → Country (ISO 3166-1 alpha-2/alpha-3) → Admin Region → District/County → Park/Reserve → Wildlife Corridor → Road Segment`. Nations without district tiers attach corridors, parks, or raw coordinate incidents directly under their ISO country node.
- **Bundled Vector Boundaries:** Country polygons are served directly from `backend/data/ne_110m_admin_0_countries.geojson` (**Natural Earth 1:110m Admin 0 Countries**, Public Domain) via `GET /api/v1/geography/boundaries`, working without external GIS rate limits.
- **Map Basemaps & Attribution:**
  - *Standard Map (default):* OpenStreetMap Standard tiles (`© OpenStreetMap contributors`).
  - *Dark Night Map:* CARTO Dark Matter tiles (`© OpenStreetMap contributors © CARTO`, non-commercial/prototyping fair-use tier; requires a commercial CARTO license for high-volume commercial deployments).
- **Global Coverage Transparency (`GET /api/v1/geography/coverage`):** Separately counts countries with verified real incidents, countries containing synthetic seed records only, unverified real reports, and registered lawful connector metadata (Natural Earth bundled active; OpenStreetMap Overpass, WDPA, GBIF tracked as unconfigured interfaces requiring explicit licensing).

---

## AI Detection Lab & Current Limitations

### Cloud Free-Tier Status (`wildlink-ai-api.onrender.com`)
- **Production Cloud Inference is Currently Disabled:** Render's Free Web Service plan provides **512 MB RAM** and an ephemeral filesystem. Empirical process telemetry shows:
  - **API-only runtime** (`FastAPI + SQLAlchemy + RandomForest risk_model.joblib`, zero PyTorch/OpenCV): **`173.2–179.5 MB` RSS** — fits safely inside 512 MB.
  - **Stage 1 (`MDV6-yolov10-c.pt` via PyTorch) alone:** **`502.6–506.8 MB` Peak RSS** (`1,497.6 MB` virtual commit) — saturates the 512 MB limit on a single frame without any species classifier loaded.
  - **Full Multi-Stage (`MegaDetector v6 + SpeciesNet v4.0.2a`):** **`709.9–804.2 MB` Peak RSS** (`1,808.9 MB` virtual commit) — causes OOM termination (`Exit 137`) on 512 MB instances.
- Because `render.yaml` deploys in `api_only` mode (`AI_DETECTION_ENABLED=false`, optional slim build via `requirements-api.txt` omitting `torch`/`ultralytics`/`cv2`), **`POST /api/v1/detections/upload` on the deployed Render Free backend safely returns `HTTP 503`** instead of crashing the API or returning fabricated wildlife predictions.

### Multi-Stage Architecture (Available Locally / on 2 GB+ Hosts)
When external model weights are provided locally or mounted via `MODEL_STORAGE_DIR` on a **2 GB+ RAM** instance:
1. **Stage 1 Localization (`MDV6-yolov10-c.pt`, `5.49 MB`):** Separates `animal` detections from `person` and `vehicle` distractors.
2. **Stage 2 Taxonomic Identification (`Google SpeciesNet v4.0.2a`, `214 MB`, `2,498` taxonomic labels mapped across `873` WILDLINK codes):** Evaluates each localized crop independently (verified coverage includes tiger, leopard, lion, elephant, deer, sambar, spotted deer, wild boar, bear, zebra, giraffe, rhino, moose, kangaroo, and domestic contrast classes).
3. **Safety, Quality & Provenance Guardrails:**
   - Ambiguous crops, coarse taxonomic rollups (`mammalia class`, `felidae family`, `blank`), low-light/severely blurred crops, or unavailable classifiers return **`"Unknown species — insufficient visual evidence"`** instead of forcing an incorrect COCO class.
   - Digital illustrations/clipart/uniform-canvas images are flagged via quality checks (`is_illustration_detected`) and blocked from polluting wildlife telemetry, corridor risk updates, or automated alerts.
   - AI detections remain strictly separate from verified `wildlife_incidents`.

### Known System Limitations
- Live cloud wildlife image detection does **not** execute on the free Render deployment; it requires either a **2 GB+ RAM server** with external weights or a separate remote inference worker.
- Module 2's `RandomForestClassifier` (`risk_model_metadata.json`) is trained on synthetic development data (`rf_risk_v1.0_synthetic`) and is a situational heuristic—not a validated forecast of real collision probabilities.
- Optional animal face-region overlays (`face_bbox`) require switching Stage 1 to `LOCALIZER_BACKEND=yoloe` (which pulls external CLIP text encoder weights); under default `MDV6-yolov10-c.pt`, `face_bbox` is omitted (`null`).
- Module 6 prevention recommendations are rule-based engineering prompts requiring field verification before construction or policy action.

---

## Backend API

All core routes (prefixed `/api/v1` except `/health`) are verified in `backend/app/api/v1/`:

| Group | Method & Endpoint | Purpose |
| :--- | :--- | :--- |
| **Health** | `GET /health` | DB connectivity, storage backend, risk model readiness, `ai_detection_enabled`, `detector_pipeline_mode` |
| **Geography & Species** | `GET /api/v1/geography/continents`, `/countries`, `/regions`, `/filters`, `/coverage`, `/boundaries`, `GET /api/v1/species` | Global hierarchy, cascading filter options, coverage counts, Natural Earth GeoJSON (`174` countries), and species hazard profiles |
| **Infrastructure** | `GET /api/v1/cameras`, `GET /api/v1/road-segments` | Monitoring station metadata and monitored road corridor definitions |
| **Risk Scoring** | `POST /api/v1/risk/predict`, `GET /api/v1/risk/road-segments` | Scikit-learn situational corridor risk prediction and latest corridor assessments |
| **Incidents** | `GET /api/v1/incidents`, `GET /incidents/{id}`, `POST /incidents`, `PATCH /incidents/{id}`, `POST /incidents/{id}/review` | Reporting, duplicate checks, edits, and audited ranger review workflow |
| **Analytics** | `GET /api/v1/analytics/summary`, `/hotspots`, `/trends` | Verified vs. unverified vs. synthetic KPI breakdowns, spatial clusters, and time/species trends |
| **Prevention** | `GET /api/v1/prevention/recommendations`, `GET /recommendations/{id}`, `POST /analyze/{road_segment_id}`, `PATCH /recommendations/{id}/status`, `GET /summary` | Evidence-gated mitigation analysis and approval lifecycle tracking |
| **Detections** | `POST /api/v1/detections/upload`, `GET /api/v1/detections` | Wildlife image detection (`503` in `api_only` mode; active locally / 2 GB+ host) and detection history |
| **Integrations** | `GET /api/v1/integrations/sources`, `POST /api/v1/integrations/incidents/import` | Registered dataset source metadata and structured import validation/ingestion |

---

## Installation & Setup

### Prerequisites
- **Python `3.11+`** (tested on Python `3.11` Docker & `3.14` Windows `.venv`)
- **Node.js `18+` / `20+`** and `npm`

### 1. Clone the Repository
```bash
git clone https://github.com/yasaswinikaluva-24/WILDLINK-AI.git
cd WILDLINK-AI
```

### 2. Backend Setup (Local API + Optional Full AI Weights)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Choose either lightweight API-only dependencies OR full local AI runtime:
pip install -r requirements.txt          # Full stack (requires external weights for live vision AI)
# pip install -r requirements-api.txt  # Lightweight API-only stack (no PyTorch / OpenCV)

copy .env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
- **Note on Local AI Weights:** Large weights (`MDV6-yolov10-c.pt` and Google `SpeciesNet v4.0.2a`) are intentionally excluded from GitHub (`.gitignore` / `.dockerignore`). Place external weights in `backend/artifacts/` (or point `MODEL_STORAGE_DIR`, `MEGADETECTOR_MODEL_PATH`, and `SPECIESNET_DIR` to your model folder) for local Detection Lab runs, or set `AI_DETECTION_ENABLED=false` and `DETECTOR_PIPELINE_MODE=api_only` to run lightweight API-only mode.

### 3. Frontend Setup
```powershell
cd frontend
npm install
copy .env.example .env
npm run dev
```
Open `http://127.0.0.1:5173` in your browser (`VITE_API_BASE_URL=http://127.0.0.1:8000`).

### 4. Automated Verification Commands
```powershell
# Backend test suite (40 tests across Modules 1-8, Global Expansion, and Multi-Stage Detection)
backend\.venv\Scripts\python.exe -m pytest -v backend\tests

# Frontend unit & integration tests + production Vite bundle
cd frontend
npm test
npm run build
```

---

## Folder Structure

```text
WILDLINK-AI/
├── README.md
├── render.yaml                             # Render Blueprint (API-only free-tier safe defaults + PostgreSQL/S3 env schema)
├── backend/
│   ├── Dockerfile                          # Multi-mode Docker build (INSTALL_AI_DEPS=true|false, binds 0.0.0.0:$PORT)
│   ├── .dockerignore                       # Excludes local DBs, uploads, tests, and external .pt/speciesnet weights
│   ├── .env.example                        # Non-secret environment template
│   ├── requirements.txt                    # Full backend + local AI dependencies
│   ├── requirements-api.txt                # Slim API-only dependencies (no PyTorch, Ultralytics, or OpenCV)
│   ├── artifacts/                          # Bundled risk_model.joblib + risk_model_metadata.json (weights gitignored)
│   ├── data/
│   │   ├── ne_110m_admin_0_countries.geojson
│   │   ├── sample_dataset.json
│   │   └── synthetic_risk_dataset.csv
│   ├── app/
│   │   ├── main.py                         # FastAPI lifecycle, outermost CORS middleware, /health
│   │   ├── config.py                       # Environment configuration, explicit CORS & model paths
│   │   ├── database.py                     # SQLite dev / psycopg v3 Postgres pool + production DB guard
│   │   ├── seed.py                         # Non-destructive Global Natural Earth + optional synthetic dev seed
│   │   ├── ai/                             # detector.py, species_classifier.py, image_quality.py, risk_model.py, feature_builder.py
│   │   ├── api/v1/                         # cameras, road_segments, risk, detections, incidents, analytics, prevention, geography, integrations
│   │   ├── models/                         # SQLAlchemy ORM models
│   │   ├── schemas/                        # Pydantic request/response schemas
│   │   └── services/                       # Domain orchestration, alert safety, storage, geography, species catalogue
│   └── tests/                              # test_module1..8, test_global_expansion, test_multistage_detection (40 tests)
└── frontend/
    ├── vercel.json                         # Vercel SPA rewrites and security headers
    ├── .env.example
    ├── package.json
    ├── vite.config.js
    └── src/
        ├── App.jsx
        ├── main.jsx                        # Bundled offline @fontsource/inter & @fontsource/jetbrains-mono
        ├── api/client.js                   # Typed fetch wrapper enforcing JSON/array API contracts
        ├── components/                     # Layout shell, GlobalFilterBar, StatCard, Badge, Pagination, StateNotice
        ├── pages/                          # DashboardPage, MapPage, DetectionLabPage, IncidentsPage, AnalyticsPage, PreventionPage
        └── test/App.test.jsx               # Frontend Vitest test suite
```

---

## Deployment Details

| Service | Configuration & Environment Notes |
| :--- | :--- |
| **Frontend (Vercel)** | Deployed from `frontend/` with `vercel.json` handling SPA rewrites and security headers. Set `VITE_API_BASE_URL=https://wildlink-ai-api.onrender.com` (no trailing slash) in Vercel Environment Variables so `/api/v1/*` routes to Render rather than Vercel's HTML rewrite. |
| **Backend (Render Docker)** | Configured in [render.yaml](render.yaml) with `rootDir: backend`, `dockerfilePath: ./Dockerfile`, `healthCheckPath: /health`, bound to `0.0.0.0:${PORT:-8000}`. Runs with `ENVIRONMENT=production`, `AI_DETECTION_ENABLED=false`, `DETECTOR_PIPELINE_MODE=api_only`, `YOLO_AUTO_DOWNLOAD=false`, `SEED_SAMPLE_DATA_ON_STARTUP=false`, and `CORS_ORIGINS` explicitly allowing both `https://wildlink-ai-frontend.vercel.app` and `https://wildlink-ai-frontend-1eyiw9k5n-yasaswini-kaluva.vercel.app` (plus local origins without wildcards). |
| **Database & Object Storage** | Production rejects local SQLite (`validate_production_database_url`) and requires an external managed PostgreSQL `DATABASE_URL` (e.g., Neon or Supabase, auto-normalized to `postgresql+psycopg://`) alongside external S3/Cloudflare R2 credentials (`STORAGE_BACKEND=s3`) so uploads and incidents never rely on ephemeral container disks. |

---

## Future Enhancements

- **Remote High-RAM Inference Worker (`DETECTOR_PIPELINE_MODE=remote`):** Offload MegaDetector v6 + Google SpeciesNet v4.0.2a execution from the 512 MB Render Free API to an external Docker inference worker (e.g., 16 GB container host) over authenticated HTTPS so live cloud image detection works while keeping the main API lightweight.
- **Render 2 GB+ Upgrade with Persistent Model Disk:** Alternatively run single-service multi-stage inference in production by provisioning a 2 GB+ RAM instance with an external model volume mounted at `MODEL_STORAGE_DIR`.
- **Validated Historical Risk Retraining:** Replace synthetic Module 2 risk baselines with validated multi-country transportation and ecological collision datasets as verified records accumulate.
- **External Biodiversity Connector Implementations:** Activate the pre-modeled Overpass (OSM road tags), WDPA Protected Planet, and GBIF connector interfaces with proper API keys and rate-limit compliance.

---

## Developer Information

- **Repository Maintainer:** `yasaswinikaluva-24` — https://github.com/yasaswinikaluva-24
- **Project Repository:** https://github.com/yasaswinikaluva-24/WILDLINK-AI
- **Issues & Contributions:** Open an issue or pull request on GitHub referencing the module (`frontend/`, `backend/`, or deployment config) and include verification steps.
