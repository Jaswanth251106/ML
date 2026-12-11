"""AquaViz Model 3 — HTTP API for the packaged H12 BLOCK packages (Level 5; default v2 since Level 7E).

    .venv_ml\\Scripts\\python.exe -m uvicorn model3_classification.api.app:app --host 127.0.0.1 --port 8000

POST /classify  v2 body: {"geography": {...}, "target_year": T, "prior": {category, assessment_year, available_date}
                | null, "features": {name: number | null, ...}}  (v1 body: no "prior")
                200: the predict.py result (v2 status OK / ABSTAIN_NO_PUBLISHED_PRIOR / ABSTAIN_OUT_OF_SCOPE;
                v1 status OK / ABSTAIN_INSUFFICIENT_DATA / ABSTAIN_OUT_OF_SCOPE)
                422: {"status": "INVALID_INPUT", "errors": [...]} for malformed JSON or invalid input
GET  /health    200: model version, model SHA-256, feature count; 503 if the model failed to load

The model is loaded once at start-up (lifespan). The request body is validated by predict.py, not by
pydantic, so that nothing is coerced (a feature sent as "1.5" is refused, not converted).
Results are screening estimates, not official CGWB/GEC assessments.
"""
from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from model3_classification.src import predict as P


def create_app(model_dir: Path | None = None) -> FastAPI:
    model_dir = Path(model_dir or os.environ.get("AQUAVIZ_MODEL3_DIR") or P.MODEL_DIR)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.classifier = None
        app.state.load_error = None
        try:
            app.state.classifier = P.load_classifier(model_dir)
        except Exception as e:                      # reported by /health; /classify answers 503
            app.state.load_error = f"{type(e).__name__}: {e}"
        yield

    app = FastAPI(title="AquaViz Model 3 — H12 groundwater category screening", version="2",
                  description=P.NOT_OFFICIAL_V2, lifespan=lifespan)

    @app.get("/health")
    def health(request: Request):
        clf = request.app.state.classifier
        if clf is None:
            return JSONResponse({"status": "unavailable", "error": request.app.state.load_error}, status_code=503)
        return {"status": "ok", "model_version": clf.version, "model_sha256": clf.meta["model_sha256"],
                "features": len(clf.features), "classes": clf.classes, "states": clf.meta["scope"]["states"]}

    @app.post("/classify")
    async def classify(request: Request):
        clf = request.app.state.classifier
        if clf is None:
            return JSONResponse({"status": "unavailable", "error": request.app.state.load_error}, status_code=503)
        try:
            payload = json.loads(await request.body())
        except (ValueError, UnicodeDecodeError) as e:
            return JSONResponse({"status": "INVALID_INPUT", "errors": [f"body is not valid JSON: {e}"]},
                                status_code=422)
        try:
            return clf.classify(payload)
        except P.InputError as e:
            return JSONResponse({"status": "INVALID_INPUT", "errors": e.errors}, status_code=422)

    return app


app = create_app()
