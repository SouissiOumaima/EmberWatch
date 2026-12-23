# Inference worker (work package 1.6): replays FIgLib sequences and posts alerts to the API.
# CPU-only PyTorch keeps the image small; weights and frames are mounted, not copied.
# onnxruntime: the demo runs the exported graphs (--onnx), 1.3 to 1.6 times faster on CPU.
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements/ requirements/
# geolocation.txt: locate() needs pyproj, and rasterio to read the DEM tiles.
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install -r requirements/base.txt -r requirements/geolocation.txt \
        "timm>=0.9" "opencv-python-headless>=4.9" "onnxruntime>=1.17"

COPY pyproject.toml README.md ./
COPY src/ src/
# Editable install: the package keeps reading src/emberwatch/geolocation/cameras.json, which a
# regular install would leave out (no package data).
RUN pip install --no-deps -e .

# Copernicus DEM tiles (scripts/geolocation/download_dem.py) in the mounted data folder.
# Without them locate() falls back to the camera position (CAMERA_POSITION).
ENV EMBERWATCH_DEM_DIR=/app/data/raw/dem

COPY backend/ backend/
COPY contracts/ contracts/
# figlib_frame_sizes.csv: original frame size per sequence, read by the worker
COPY configs/ configs/

ENTRYPOINT ["python", "-m", "backend.app.workers.inference_worker"]
