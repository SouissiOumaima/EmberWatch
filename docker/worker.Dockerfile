# Inference worker (work package 1.6): replays FIgLib sequences and posts alerts to the API.
# CPU-only PyTorch keeps the image small; weights and frames are mounted, not copied.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements/ requirements/
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install -r requirements/base.txt "timm>=0.9" "opencv-python-headless>=4.9"

COPY pyproject.toml README.md ./
COPY src/ src/
RUN pip install --no-deps .

COPY backend/ backend/
COPY contracts/ contracts/

ENTRYPOINT ["python", "-m", "backend.app.workers.inference_worker"]
