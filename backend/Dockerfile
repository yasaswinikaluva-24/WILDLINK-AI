FROM python:3.11-slim

# Set INSTALL_AI_DEPS=false for a slim API-only container (<512 MB RAM on Render Free).
# Default INSTALL_AI_DEPS=true builds the full runtime ready for external MegaDetector + SpeciesNet weights (2 GB+ RAM).
ARG INSTALL_AI_DEPS=true

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    OMP_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    YOLO_CONFIG_DIR=/app/artifacts/.ultralytics \
    ENVIRONMENT=production \
    MODEL_STORAGE_DIR=/app/artifacts \
    PORT=8000

WORKDIR /app

# Minimal system libraries for Pillow / OpenCV headless runtime
RUN apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 \
    libgl1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt requirements-api.txt ./

# Install either full AI runtime (CPU-only PyTorch first to minimize size) or lightweight API-only stack
RUN pip install --upgrade pip && \
    if [ "$INSTALL_AI_DEPS" = "true" ]; then \
        pip install --index-url https://download.pytorch.org/whl/cpu torch torchvision && \
        pip install -r requirements.txt && \
        pip uninstall -y opencv-python && \
        pip install --no-deps opencv-python-headless; \
    else \
        pip install -r requirements-api.txt; \
    fi

# Copy application source, Natural Earth Global Expansion boundaries, and bundled baseline Risk artifacts.
# External MegaDetector v6 and Google SpeciesNet v4.0.2a weights stay outside GitHub/Docker layers.
COPY app ./app
COPY data/sample_dataset.json ./data/sample_dataset.json
COPY data/synthetic_risk_dataset.csv ./data/synthetic_risk_dataset.csv
COPY data/synthetic_risk_dataset.metadata.json ./data/synthetic_risk_dataset.metadata.json
COPY data/ne_110m_admin_0_countries.geojson ./data/ne_110m_admin_0_countries.geojson
COPY data/uploads/.gitkeep ./data/uploads/.gitkeep
COPY artifacts/risk_model.joblib ./artifacts/risk_model.joblib
COPY artifacts/risk_model_metadata.json ./artifacts/risk_model_metadata.json

RUN mkdir -p /app/artifacts/.ultralytics /app/artifacts/speciesnet /app/data/uploads

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\", \"8000\")}/health')"

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
