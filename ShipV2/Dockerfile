# Brain2 ShipV2 on Google Cloud Run.
# Build context MUST be this ShipV2 directory (docker build -t brain2-shipv2 .)
# The ECAPA checkpoint is copied into .runtime/models/embedding_model.ckpt
# before building; brain2/ecapa.py resolves it there (or via
# SHIPV1_ECAPA_CHECKPOINT) without needing the D:/HuggingFace_models tree.
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8080 \
    SHIPV1_HOST=0.0.0.0 \
    SHIPV1_ECAPA_CHECKPOINT=/app/.runtime/models/embedding_model.ckpt

WORKDIR /app

# libgomp1: OpenMP runtime needed by torch/onnxruntime CPU wheels on slim.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# silero-vad is a hard pipeline dependency (brain2/speech.py imports it and
# reads its version) in addition to numpy/torch + the paid Gemini clients.
RUN pip install --no-cache-dir numpy torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir google-genai google-auth requests silero-vad scipy

COPY brain2/ ./brain2/
COPY main.py ./main.py
RUN mkdir -p /app/.runtime

EXPOSE 8080

# Cloud Run injects PORT; main.py serve defaults host/port from the environment
# (SHIPV1_HOST=0.0.0.0 above). Persistent state is synced from/to the GCS
# mount at SHIPV1_PERSIST_DIR by brain2/cloud_sync.py (no-op when unset).
CMD ["python", "main.py", "serve"]
