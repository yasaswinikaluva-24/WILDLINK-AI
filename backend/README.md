# WILDLINK AI — Backend (Modules 1–7)

FastAPI + SQLAlchemy + SQLite + Scikit-learn + Ultralytics YOLO backend for **WILDLINK AI**.

## Prerequisites
- Python 3.11+ (verified on Python 3.14)

## Setup & Installation

From the `backend` directory:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

> **Windows Application Control Note:** If Windows Application Control blocks compiled SQLAlchemy Cython extensions (`.pyd`), install pure-Python SQLAlchemy with:
> `pip install "sqlalchemy>=2.0.35,<2.1" --no-binary sqlalchemy --force-reinstall`

## YOLO Animal Detection Setup & Limitations (Module 3)

Module 3 uses `ultralytics` **YOLOv8n** (`yolov8n.pt`) by default for lightweight CPU image detection inside `app/ai/detector.py`.

1. **Configuring Model Weights:**
   - Default path: `backend/artifacts/yolov8n.pt` (override via `YOLO_MODEL_PATH`).
   - To allow Ultralytics to download `yolov8n.pt` automatically when internet access is available, set `YOLO_AUTO_DOWNLOAD=true` in `.env` (defaults to `false` so missing weights fail explicitly with `503 Service Unavailable` instead of silently pretending detection succeeded).
   - A custom wildlife-trained `.pt` model can be plugged in via `YOLO_MODEL_PATH`.

2. **Supported Classes & Honest Limitations:**
   - Standard COCO-pretrained YOLOv8n only detects 10 general animal classes: `bird`, `cat`, `dog`, `horse`, `sheep`, `cow` (mapped to `cattle`), `elephant`, `bear`, `zebra`, `giraffe`.
   - Regional road wildlife such as `deer`, `spotted_deer`, `sambar`, `wild_boar`, `tiger`, or `leopard` are **not** native COCO classes; automated detection is not reliable species classification without domain-specific fine-tuning.
   - Alerts created from image uploads are explicitly marked as automated situational warnings (`NOT a verified collision incident`).

3. **Upload Security:**
   - Accepts only `.jpg`, `.jpeg`, `.png`, `.webp` with matching MIME types (`image/jpeg`, `image/png`, `image/webp`) and verified image headers.
   - Enforces a 10 MB default upload cap (`MAX_UPLOAD_SIZE_BYTES`), re-encodes images into UUID filenames inside `backend/data/uploads/`, and never exposes internal filesystem paths in API responses.

## Training & Evaluating the Risk Model (Module 2)

Module 2 uses a `RandomForestClassifier` pipeline inside `app/ai/risk_model.py` paired with feature engineering in `app/ai/feature_builder.py`. When real verified collision data is unavailable, it trains on a clearly labelled synthetic development dataset (`backend/data/synthetic_risk_dataset.csv`).

Run training and evaluation manually:

```powershell
cd backend
python -m app.ai.train_risk_model
```

This generates/reads the synthetic dataset, evaluates stratified 80/20 holdout and 5-fold cross-validation metrics (explicitly tagged `SYNTHETIC_DEV_EVALUATION_ONLY`), and saves:
- `backend/artifacts/risk_model.joblib`
- `backend/artifacts/risk_model_metadata.json` (including SHA-256 integrity checksum)

> **Important Disclaimer:** Metrics from the synthetic dataset measure internal model consistency on synthetic rules and **must not** be presented as real-world collision prediction accuracy.

## Running the Server

```powershell
cd backend
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

On startup, the backend automatically:
1. Creates `backend/data/wildlink.db` and all 5 SQLite tables (`road_segments`, `cameras`, `detections`, `risk_predictions`, `alerts`).
2. Seeds the clearly labelled synthetic sample dataset (`backend/data/sample_dataset.json`) if the database is empty.
3. Verifies and loads `backend/artifacts/risk_model.joblib` (or trains the baseline synthetic model if artifacts do not exist yet).

## API Usage

- **Interactive Swagger Docs:** http://127.0.0.1:8000/docs
- **Health Check:** `GET http://127.0.0.1:8000/health`
- **Cameras:** `GET http://127.0.0.1:8000/api/v1/cameras`
- **Road Segments:** `GET http://127.0.0.1:8000/api/v1/road-segments`
- **Predict Road-Segment Risk:** `POST http://127.0.0.1:8000/api/v1/risk/predict`
  ```json
  {
    "road_segment_id": 1,
    "weather_condition": "fog",
    "time_of_day": "dusk",
    "visibility_meters": 65,
    "traffic_volume_level": "high",
    "species": "elephant",
    "animal_count": 2
  }
  ```
- **Road-Segment Risk Overview:** `GET http://127.0.0.1:8000/api/v1/risk/road-segments`
- **Upload Wildlife Image for YOLO Detection:** `POST http://127.0.0.1:8000/api/v1/detections/upload` (`multipart/form-data` with `file`, optional `camera_id`, `road_segment_id`, `confidence_threshold`, and contextual weather/visibility fields)
- **Detection History:** `GET http://127.0.0.1:8000/api/v1/detections`
- **Submit Manual Incident Report:** `POST http://127.0.0.1:8000/api/v1/incidents` (starts unverified with `status="submitted"` and automatically flags nearby spatial/temporal duplicates for human review without deleting them)
- **List / Filter / Update / Review Incidents:**
  - `GET http://127.0.0.1:8000/api/v1/incidents`
  - `GET http://127.0.0.1:8000/api/v1/incidents/{incident_id}`
  - `PATCH http://127.0.0.1:8000/api/v1/incidents/{incident_id}`
  - `POST http://127.0.0.1:8000/api/v1/incidents/{incident_id}/review` (transitions `submitted` / `under_review` / `verified` / `rejected`; only verified incidents with a `road_segment_id` integrate into Module 2 risk calculations)
- **Geospatial Analysis & Dashboard Summaries (Module 4):**
  - `GET http://127.0.0.1:8000/api/v1/analytics/summary`
  - `GET http://127.0.0.1:8000/api/v1/analytics/hotspots`
  - `GET http://127.0.0.1:8000/api/v1/analytics/trends`
- **Prevention Intelligence & Recommendations (Module 6):**
  - `POST http://127.0.0.1:8000/api/v1/prevention/analyze/{road_segment_id}`
  - `GET http://127.0.0.1:8000/api/v1/prevention/recommendations`
  - `GET http://127.0.0.1:8000/api/v1/prevention/recommendations/{recommendation_id}`
  - `PATCH http://127.0.0.1:8000/api/v1/prevention/recommendations/{recommendation_id}/status`
  - `GET http://127.0.0.1:8000/api/v1/prevention/summary`

## Prevention Intelligence Guardrails (Module 6)

- **Decision-Support Only:** Recommendations in `prevention_recommendations` require human engineering/ecological review (`requires_human_review=true`) and never claim guaranteed collision prevention.
- **Evidence Tiering & Priority Capping:** Recommendations backed strictly by synthetic data, unverified reports, or synthetic-model scores are labelled (`synthetic_or_model_only` / `unverified_reports_only`) and capped at `Moderate` priority; costly crossing or fencing feasibility assessments require verified real corridor evidence.
- **Insufficient Evidence:** Segments without sufficient verified or contextual evidence receive a `Low`-priority `insufficient_evidence_advisory` rather than fabricated interventions.
- **Duplicate Prevention:** Rerunning `POST /api/v1/prevention/analyze/{road_segment_id}` updates existing active recommendations in place and preserves dismissed human decisions.

## Incident Verification & Geospatial Limitations (Module 4)

- **No Auto-Verification:** Community and manual reports always start in `submitted` status and must be explicitly reviewed before being marked `verified`.
- **Duplicate Flagging:** Configurable thresholds (`INCIDENT_DUPLICATE_DISTANCE_METERS=500`, `INCIDENT_DUPLICATE_TIME_WINDOW_MINUTES=120`) flag likely duplicate reports for review without automatically deleting them.
- **Hotspot Disclaimer:** Spatial hotspot clusters summarize historical reported coordinates and **do not** prove or guarantee future collision risk. Unverified reports are excluded by default from hotspots and trends (`include_unverified=false`).

## Running Tests

```powershell
cd backend
python -m pytest -v
```

## Security & Reliability Hardening (Module 7)

- **Upload Validation & Cleanup:** Uploaded images are restricted by extension, MIME type, Pillow header verification, and `MAX_UPLOAD_SIZE_BYTES`, re-encoded into UUID filenames inside `backend/data/uploads/`, and automatically unlinked if YOLO inference fails or database commit aborts.
- **No Internal Path or Stack-Trace Leakage:** Global `SQLAlchemyError` and unhandled exception handlers return generic `500` payloads while logging diagnostics server-side; YOLO unavailable responses (`503`) avoid exposing full filesystem paths.
- **Security Headers & CORS:** Responses include `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy: strict-origin-when-cross-origin`, with explicit CORS origins (`5173` and `4173` by default) and explicit HTTP methods.
- **Atomic Workflows:** Detection persistence + risk prediction + alert creation, as well as incident verification + historical count update + risk prediction, commit atomically per request.
