# WILDLINK AI — Wildlife Road-Collision Prediction & Prevention System

WILDLINK AI is a full-stack conservation and road-safety decision-support platform built across **Modules 1–8**:

- **Frontend:** React + Vite + Tailwind CSS + Leaflet + Recharts (`frontend/`)
- **Backend API:** Python + FastAPI + SQLAlchemy (`backend/`)
- **AI Modules:** Multi-stage Wildlife Detection (`MDV6-yolov10-c.pt` localization + Google SpeciesNet v4.0.2a 2,498-taxon classification, with configurable `YOLOE` / `BioCLIP` / `YOLOv8n` adapters and uncertainty gates) + Scikit-learn `RandomForestClassifier` situational risk estimation
- **Persistence:** SQLite for local development; PostgreSQL (`psycopg` v3) + S3-compatible object storage (Cloudflare R2 / AWS S3 / Supabase Storage) for cloud production

---

## Architecture Overview

```text
[Vercel SPA (React + Vite)]
   │  VITE_API_BASE_URL=https://<backend-host>
   ▼
[FastAPI Backend (Docker / Render 2GB+ or HF Spaces)]
   ├──► [Managed PostgreSQL (Neon / Supabase)]   (road_segments, cameras, detections,
   │                                              risk_predictions, alerts, wildlife_incidents,
   │                                              prevention_recommendations)
   ├──► [S3 / Cloudflare R2 (STORAGE_BACKEND=s3)] (sanitized UUID image uploads)
   └──► [AI Engines]
         ├── Scikit-learn RandomForest (artifacts/risk_model.joblib + SHA-256 metadata)
         ├── Stage 1 Localizer: MegaDetector v6 Compact (artifacts/MDV6-yolov10-c.pt, 5.49 MB)
         └── Stage 2 Classifier: Google SpeciesNet v4.0.2a (artifacts/speciesnet/, 214 MB, 2,498 taxa)
```

---

## Local Development

### 1. Backend
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### 2. Frontend
```powershell
cd frontend
npm install
copy .env.example .env
npm run dev
```
Open `http://127.0.0.1:5173`.

---

## Cloud Deployment Guide (Module 8)

> **Important Deployment Status Note:** This repository includes complete production deployment configurations (`frontend/vercel.json`, `backend/Dockerfile`, `render.yaml`, `backend/.env.example`), PostgreSQL driver support (`psycopg[binary]`), and S3/R2 storage support (`boto3`). Live cloud deployment requires pushing the repo to GitHub and authenticating your Vercel, Render (or Docker host), PostgreSQL, and R2/S3 accounts.

### 1. Managed Database (Neon or Supabase PostgreSQL)
- Provision a PostgreSQL database (e.g., **Neon** 1 GB free tier or **Supabase** 500 MB free tier).
- Copy the connection string (`postgresql://USER:PASSWORD@HOST:5432/DB?sslmode=require`).
- `backend/app/database.py` automatically normalizes `postgres://` and `postgresql://` to `postgresql+psycopg://`, enables `pool_pre_ping=True`, and recycles idle connections (`pool_recycle=300`) so serverless Postgres sleep wakeups recover cleanly.
- Tables are initialized non-destructively via `Base.metadata.create_all(..., checkfirst=True)` on startup. Set `SEED_SAMPLE_DATA_ON_STARTUP=false` in production so synthetic sample rows are not seeded into live field databases.

### 2. Persistent Image Storage (Cloudflare R2 or AWS S3)
- Cloud PaaS container filesystems (e.g., Render Free) are **ephemeral**—local files are wiped on restart/redeploy.
- Set `STORAGE_BACKEND=s3` and configure:
  - `S3_BUCKET_NAME`
  - `S3_ENDPOINT_URL` (for Cloudflare R2: `https://<account_id>.r2.cloudflarestorage.com`)
  - `S3_REGION` (`auto` for R2)
  - `S3_ACCESS_KEY_ID` and `S3_SECRET_ACCESS_KEY` (stored as cloud secret env vars, never committed)
- Uploaded images are validated, re-encoded into UUID filenames, uploaded to object storage, run through YOLO via a temporary file that is immediately deleted in a `finally` block, and recorded by key in `detections.image_path`.

### 3. Backend Deployment (Render / Docker Host)
- **Measured RAM & Render Free (`512 MB`) API-Only Mode:**
  - Measured resident memory without PyTorch (`AI_DETECTION_ENABLED=false`, `DETECTOR_PIPELINE_MODE=api_only`): **`179.5 MB` RSS** (FastAPI + PostgreSQL + Natural Earth + RandomForest risk model), which fits safely within Render Free's **512 MB RAM**.
  - Measured resident memory with `MegaDetector v6 (MDV6-yolov10-c.pt)` + `Google SpeciesNet v4.0.2a` loaded and running inference: **`709.9–804.2 MB` RSS (`~1.8 GB` virtual commit)** — exceeding 512 MB RAM.
  - Because `render.yaml` defaults to `AI_DETECTION_ENABLED=false` and `DETECTOR_PIPELINE_MODE=api_only`, all non-vision APIs (Dashboard, Global Map, Natural Earth boundaries, Incidents, Risk Estimation, Prevention, Analytics) operate safely on Render Free while `POST /api/v1/detections/upload` returns an explicit `503` API-only notice.
  - Optionally pass `--build-arg INSTALL_AI_DEPS=false` to [backend/Dockerfile](file:///C:/Users/Lenovo/OneDrive/Desktop/WILDLINK-AI/backend/Dockerfile) to build a slimmer container via [requirements-api.txt](file:///C:/Users/Lenovo/OneDrive/Desktop/WILDLINK-AI/backend/requirements-api.txt).
  - For live multi-stage SpeciesNet + MegaDetector inference on Render, upgrade to a **2 GB+ RAM plan** (e.g., Render Standard 2 GB) with an attached Persistent Disk, mount external model weights outside GitHub (`MODEL_STORAGE_DIR`, `MEGADETECTOR_MODEL_PATH`, `SPECIESNET_DIR`), and set `AI_DETECTION_ENABLED=true`, `DETECTOR_PIPELINE_MODE=multistage`.
- **Render Blueprint Settings ([render.yaml](file:///C:/Users/Lenovo/OneDrive/Desktop/WILDLINK-AI/render.yaml)):**
  - `runtime: docker`, `rootDir: backend`, `dockerfilePath: ./Dockerfile`, `healthCheckPath: /health`, server bound via `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1`.
  - When `ENVIRONMENT=production`, `validate_production_database_url` rejects local SQLite unless `ALLOW_SQLITE_IN_PRODUCTION=true`, and `validate_cors_origins` rejects empty/wildcard (`*`) `CORS_ORIGINS`. `DEFAULT_CORS_ORIGINS` and `render.yaml` explicitly permit both `https://wildlink-ai-frontend.vercel.app` and `https://wildlink-ai-frontend-1eyiw9k5n-yasaswini-kaluva.vercel.app` alongside local development origins.

### 4. Frontend Deployment (Vercel)
- Deploy the `frontend/` directory to Vercel (`frontend/vercel.json` configures Vite build, SPA catch-all rewrites so refreshing `/map`, `/detections`, `/incidents`, `/analytics`, `/prevention` never returns `404`, and security headers).
- Set `VITE_API_BASE_URL` in Vercel Project Settings → Environment Variables to your public backend URL (no trailing slash).

---

## Operational Runbook & Backups

- **Health & Readiness Check:** `GET /health` verifies SQLite/PostgreSQL connectivity (`SELECT 1`) and returns `environment`, `storage_backend`, `risk_model_loaded`, and `yolo_model_loaded`.
- **Logging & Secrets:** Structured logs are emitted to stdout/stderr; secrets (`DATABASE_URL`, `S3_SECRET_ACCESS_KEY`) must only reside in cloud secret managers or gitignored `.env` files.
- **Backup & Recovery:** Enable automated snapshots/point-in-time recovery on your managed PostgreSQL provider (Neon/Supabase) and bucket versioning/lifecycle policies on Cloudflare R2/S3. Re-running `init_db()` on an empty recovery DB restores schema cleanly without destructive drops.
- **Known Limitations:**
  - Module 2's baseline `RandomForestClassifier` is trained on synthetic development data (`rf_risk_v1.0_synthetic`), not validated historical crash records.
  - Stage 1 `MDV6-yolov10-c.pt` detects `animal`, `person`, and `vehicle`; optional `face_bbox` localization requires `LOCALIZER_BACKEND=yoloe` (which downloads/caches `mobileclip_blt.ts`, 572 MB).
  - Stage 2 Google SpeciesNet v4.0.2a (`always_crop_99710272_22x8_v12_epoch_00148.pt`, 2,498 labels across 873 mapped WILDLINK codes) uses supervised EfficientNetV2-M classification on 480×480 crops; ambiguous/low-light/blurry inputs or coarse family rollups abstain cleanly with `"Unknown species — insufficient visual evidence"` rather than forcing a COCO class.
  - Illustration/artwork screening combines heuristic flat-fill/canvas analysis with Stage 2 quality checks and excludes flagged images from automated database detections, risk updates, and alerts.
  - Module 6 recommendations are rule-based decision-support assessments requiring human engineering and ecological verification.

---

## Multi-Stage Wildlife Detection & Species Identification

1. **Evaluated & Bundled Models:**
   - **Stage 1 Localization (`LOCALIZER_BACKEND=megadetector`, default):** **MegaDetector v6 Compact (`MDV6-yolov10-c.pt`, `5.49 MB`)** separates `animal` from `person` and `vehicle` cleanly on CPU. Configurable **Ultralytics YOLOE (`yoloe-11s-seg.pt`, `26.52 MB`)** and legacy **COCO YOLOv8n (`yolov8n.pt`, `6.25 MB`)** remain supported (`yolov8n.pt` raw labels alone are gated behind Stage 2 safety checks so tigers/leopards are never mislabeled as dogs).
   - **Stage 2 Taxonomic Identification (`SPECIES_CLASSIFIER_BACKEND=speciesnet`, default):** **Google SpeciesNet v4.0.2a (`always_crop_99710272_22x8_v12_epoch_00148.pt`, `214 MB`, Apache 2.0)** with **`2,498` verified taxonomic labels** (mapped across **`873` distinct codes**, explicitly verifying coverage for `tiger`, `leopard`, `lion`, `elephant`, `deer`, `sambar`, `spotted_deer`, `wild_boar`, `bear`, `zebra`, `giraffe`, `rhino`, `moose`, `kangaroo`, plus domestic contrast classes `dog`, `cat`, `cattle`, `horse`, `sheep`). An optional **BioCLIP (`hf-hub:imageomics/bioclip`)** adapter is also implemented in [species_classifier.py](file:///C:/Users/Lenovo/OneDrive/Desktop/WILDLINK-AI/backend/app/ai/species_classifier.py).
2. **Safety & Reliability Controls:**
   - Unknown/blurry/low-contrast/missing-Stage-2 detections return `"Unknown species — insufficient visual evidence"` (`identification_status: "unknown_insufficient_evidence"`).
   - Non-animal objects (`person`, `vehicle`) are filtered from wildlife detection alerts.
   - Artwork/illustrations are flagged (`is_illustration_detected`) and never persist verified collision incidents or fire alerts.
   - AI detections remain strictly separated from human-reviewed `wildlife_incidents` and store `model_name`, `model_version`, `stage1_model_name`, `stage2_model_name`, and provenance notes.
3. **Hardware Requirements:**
   - CPU inference runs on Windows/Linux (`~1.2 GB–1.8 GB` resident RAM when MegaDetector v6 + SpeciesNet v4.0.2a + PyTorch are loaded); **Render 512 MB Free Tier is insufficient**—deploy with **2 GB+ RAM** (e.g., Render Standard or Hugging Face Spaces Docker).

---

- **Testing:** `40` backend tests (`test_module1.py`–`test_module8_production.py`, `test_global_expansion.py`, `test_multistage_detection.py`) and `9` frontend Vitest suite tests (`App.test.jsx`).

---

## UI Polish Module (Fonts, Collapsible Filters, Dark Night Map & Responsive Layout)

1. **Offline Bundled Typography (`@fontsource/inter`, `@fontsource/jetbrains-mono`):**
   - [main.jsx](file:///C:/Users/Lenovo/OneDrive/Desktop/WILDLINK-AI/frontend/src/main.jsx) bundles `Inter` (`400`, `500`, `600`, `700`) and `JetBrains Mono` (`400`, `600`, `700`) directly into the Vite build without external font CDNs, with system fallbacks (`system-ui`, `-apple-system`, `Segoe UI`, `Roboto`, `ui-monospace`, `Consolas`).
   - `Inter` renders general UI text; `JetBrains Mono` renders coordinates, ISO country codes, technical identifiers, and numeric KPIs.
2. **Collapsible Global Filter Bar ([GlobalFilterBar.jsx](file:///C:/Users/Lenovo/OneDrive/Desktop/WILDLINK-AI/frontend/src/components/common/GlobalFilterBar.jsx)):**
   - Accessible toggle button (`aria-expanded`, `aria-controls`, keyboard focusable) collapses the filter grid while preserving an active-filter count badge, compact summary pills (`Continent`, `Country`, `Species`, dates, etc.), and a `Reset Filters` action even when collapsed.
   - All provenance banners and data-quality notices remain visible regardless of filter collapse state.
3. **Dark Map / Night Monitoring Mode ([MapPage.jsx](file:///C:/Users/Lenovo/OneDrive/Desktop/WILDLINK-AI/frontend/src/pages/MapPage.jsx)):**
   - Scoped strictly to the Interactive Map container (`Standard Map` default vs. `Dark Night Map`), leaving the surrounding application theme unchanged.
   - **Standard Basemap:** OpenStreetMap Standard (`https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png`, `&copy; OpenStreetMap contributors`, ODbL / OSM tile usage policy).
   - **Dark Night Basemap:** CARTO Dark Matter (`https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png`, `&copy; OpenStreetMap contributors &copy; CARTO`, free for non-commercial / prototyping fair use; commercial deployments or high-volume tile traffic require a CARTO license).
   - Preserves Natural Earth boundaries (brightened stroke contrast in dark mode), risk corridor colors (`Low`, `Moderate`, `High`, `Critical`), detections, stations, hotspots, popups, and risk legend.
4. **Responsive Layout Polish & Known Limitations:**
   - Tightened vertical rhythm, added `overflow-x-hidden` and `min-w-0` grid safeguards, and adjusted responsive map height (`400px` mobile / `460px` tablet / `520px` desktop) for `1366×768`, `1280×720`, tablet, and mobile viewports.
   - Live basemap tiles still require browser internet access to fetch raster tiles from OpenStreetMap or CARTO; bundled country boundary GeoJSON overlays and local UI fonts load completely offline.

---

## Global Wildlife Road-Safety Intelligence Upgrade

WILDLINK AI preserves Modules 1–8 and extends the platform globally:

1. **Flexible Global Geographic Hierarchy (`geographic_regions` + normalized ISO columns):**
   - Supports `World → Continent → Country (ISO 3166-1 alpha-2/alpha-3) → Flexible Administrative Region → District/County → Park/Reserve → Wildlife Corridor → Road Segment`.
   - Countries without state/district structures attach parks, corridors, or coordinate incidents directly under their ISO country node without requiring administrative sub-levels.
   - Startup executes idempotent non-destructive schema migration (`_ensure_global_columns`) for existing SQLite or PostgreSQL databases.
2. **Global Country Boundary GeoJSON (`Natural Earth 1:110m Admin 0 Countries`):**
   - Served via `GET /api/v1/geography/boundaries` from [ne_110m_admin_0_countries.geojson](file:///C:/Users/Lenovo/OneDrive/Desktop/WILDLINK-AI/backend/data/ne_110m_admin_0_countries.geojson) under **Public Domain (Natural Earth)**.
   - Leaflet Map supports `"Zoom to World"`, country click inspection, geolocated detection markers, real segments, verified incidents, historical hotspots, and clear empty states where regions have zero ingested telemetry.
3. **Reusable Cascading Filters & Honest Global Coverage (`GET /api/v1/geography/filters`, `GET /api/v1/geography/coverage`):**
   - Filter across Continent, ISO Country, Admin Region, District/County, Park/Reserve, Wildlife Corridor, Species, Date range, and spatial `bbox` (`min_lng,min_lat,max_lng,max_lat`).
   - Coverage metrics strictly separate **verified real incidents**, **unverified real reports**, and **synthetic development records**.
4. **Globally Extensible Species Catalogue (`GET /api/v1/species`):**
   - Documents regional species across Asia, Africa, Europe, North America, South America, and Australia/Oceania with collision hazard weights.
   - Explicitly flags `yolo_coco_supported: true` **only** for the 10 standard COCO classes (`bird`, `cat`, `dog`, `horse`, `sheep`, `cow`/`cattle`, `elephant`, `bear`, `zebra`, `giraffe`) and marks non-COCO wildlife (deer, moose, elk, wild boar, kangaroo, wombat, jaguar, tapir, tiger, leopard, gaur) as requiring custom regional detector weights.
5. **Lawful Data-Import & Registry Architecture (`GET /api/v1/integrations/sources`, `POST /api/v1/integrations/incidents/import`):**
   - Tracks source URLs, license terms, coverage scope, verification policies, and limitations for Natural Earth (`active_bundled`), OpenStreetMap Overpass (`not_configured_interface_only`), WDPA Protected Planet (`not_configured_interface_only`), GBIF (`not_configured_interface_only`), Official Transport Portals (`configured_ready`), and Community Reports (`configured_ready` — never auto-verified).

---

## Testing

```powershell
# Backend (Modules 1–4, 6, 7, 8 & Global Expansion)
cd backend
python -m pytest -v

# Frontend
cd frontend
npm test
npm run build
```
