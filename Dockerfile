# AquaViz Model 3 API (ALL-INDIA Level 5, package classification-allindia-v3). Not deployed by the project.
# Build:  docker build -t aquaviz-model3:v3 .
# Run:    docker run -p 7860:7860 aquaviz-model3:v3        (Render sets $PORT; Hugging Face Spaces uses 7860)
# Python matches metadata.json library_versions.python (3.13).
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=7860
WORKDIR /app

COPY requirements-api.txt .
RUN pip install --no-cache-dir -r requirements-api.txt

# Only the inference code, the v3 package and the response contract (.dockerignore keeps every data folder out).
COPY model3_classification/__init__.py model3_classification/__init__.py
COPY model3_classification/src/__init__.py model3_classification/src/predict.py model3_classification/src/
COPY model3_classification/api/ model3_classification/api/
COPY models/model3_allindia_v3/ models/model3_allindia_v3/
COPY docs/contracts/ docs/contracts/
COPY reports/aquaviz_units_v3.geojson reports/aquaviz_districts_tier_c.geojson reports/aquaviz_unit_index_v3.json reports/

RUN useradd --create-home appuser
USER appuser
EXPOSE 7860
CMD ["sh", "-c", "uvicorn model3_classification.api.app:app --host 0.0.0.0 --port ${PORT}"]
