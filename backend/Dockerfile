FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    OMP_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    YOLO_CONFIG_DIR=/app/artifacts/.ultralytics \
    ENVIRONMENT=production \
    PORT=8000

WORKDIR /app

# Minimal system libraries for Pillow / OpenCV headless runtime
RUN apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 \
    libgl1 \
    && rm -rf /var/lib/apt/lists/*

# Install CPU-only PyTorch first to minimize image size & RAM footprint
RUN pip install --upgrade pip && \
    pip install --index-url https://download.pytorch.org/whl/cpu torch torchvision

COPY requirements.txt ./
# Replace opencv-python with opencv-python-headless if needed in server container
RUN pip install -r requirements.txt && \
    pip install --no-deps opencv-python-headless

COPY app ./app
COPY data/sample_dataset.json ./data/sample_dataset.json
COPY data/synthetic_risk_dataset.csv ./data/synthetic_risk_dataset.csv
COPY data/synthetic_risk_dataset.metadata.json ./data/synthetic_risk_dataset.metadata.json
COPY artifacts/risk_model.joblib ./artifacts/risk_model.joblib
COPY artifacts/risk_model_metadata.json ./artifacts/risk_model_metadata.json

# Pre-download lightweight yolov8n.pt weights at image build time (optional override via YOLO_MODEL_PATH)
RUN mkdir -p /app/artifacts/.ultralytics /app/data/uploads && \
    python -c "from ultralytics import YOLO; YOLO('/app/artifacts/yolov8n.pt')"

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\", \"8000\")}/health')"

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
