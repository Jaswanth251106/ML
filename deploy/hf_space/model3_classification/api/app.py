"""AquaViz Model 3 — HTTP API (Level 5; default v3 = ALL-INDIA tiered package since ALL-INDIA Level 5).

    .venv_ml\\Scripts\\python.exe -m uvicorn model3_classification.api.app:app --host 127.0.0.1 --port 8000

POST /classify  v3 body: {"unit": {"unit_id": "LGD_BLOCK:1234", "state": "..."}, "target_year": T,
                "features": {environmental input: number | null} | null}. Every 200 response, for every package,
                follows docs/contracts/aquaviz_model_response_v1.json (predict.respond). Tiers A and B: the last published
                category (persistence), Tier A plus the rf|none change risk; Tier C: official history only. Target-year SoE / category inputs are refused (422).
                Legacy v2 body: {"geography": {...}, "target_year": T, "prior": {category, assessment_year, available_date}
                | null, "features": {name: number | null, ...}}  (v1 body: no "prior")
                200: the contract response (v3 status OK / OFFICIAL_HISTORY_ONLY / ABSTAIN_UNKNOWN_UNIT /
                ABSTAIN_NO_PUBLISHED_PRIOR; legacy packages keep their own status values inside the contract)
                422: {"status": "INVALID_INPUT", "errors": [...]} for malformed JSON or invalid input
GET  /units, /units/{unit_id}, /map, /codes   read-only views for the frontend (v3 package only, else 503);
                see docs/API_GUIDE_FOR_FRONTEND.md
CORS origins: env AQUAVIZ_CORS_ORIGINS, comma separated (default "*").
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
from typing import Literal

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

from model3_classification.api.atlas import CODES, TIERS, Atlas
from model3_classification.src import predict as P

GEO_DIR = P.ROOT / "reports"
Year = Query(None, ge=2000, le=2100)


def create_app(model_dir: Path | None = None) -> FastAPI:
    model_dir = Path(model_dir or os.environ.get("AQUAVIZ_MODEL3_DIR") or P.MODEL_DIR)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.classifier = None
        app.state.load_error = None
        app.state.atlas = None
        try:
            app.state.classifier = P.load_classifier(model_dir)
            if isinstance(app.state.classifier, P.ClassifierV3):
                app.state.atlas = Atlas(app.state.classifier, GEO_DIR)
        except Exception as e:                      # reported by /health; /classify answers 503
            app.state.load_error = f"{type(e).__name__}: {e}"
            app.state.classifier = None
        yield

    app = FastAPI(title="AquaViz Model 3 — groundwater category screening", version="3",
                  description=P.NOT_OFFICIAL_V3, lifespan=lifespan)
    origins = [o.strip() for o in os.environ.get("AQUAVIZ_CORS_ORIGINS", "*").split(",") if o.strip()]
    app.add_middleware(GZipMiddleware, minimum_size=1024)       # /units and /map are megabytes uncompressed
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST"], allow_headers=["*"])

    def error(code: int, status: str, errors: list) -> JSONResponse:
        return JSONResponse({"status": status, "errors": errors}, status_code=code)

    @app.exception_handler(RequestValidationError)
    async def bad_query(request: Request, exc: RequestValidationError):
        return error(422, "INVALID_INPUT", [f"{e['loc'][-1]}: {e['msg']}" for e in exc.errors()])

    def with_atlas(request: Request, view):
        atlas = request.app.state.atlas
        if atlas is None:
            return JSONResponse({"status": "unavailable", "error": request.app.state.load_error
                                 or "these endpoints need the v3 package"}, status_code=503)
        return view(atlas)

    @app.get("/units")
    def units(request: Request, state: str | None = None, district: str | None = None,
              tier: Literal["A", "B", "C"] | None = None, target_year: int | None = Year):
        return with_atlas(request, lambda a: JSONResponse(a.units(state, district, tier, target_year)))

    @app.get("/units/{unit_id}")
    def unit(request: Request, unit_id: str, target_year: int | None = Year):
        def view(a):
            found = a.detail(unit_id, target_year)
            return found if found else error(404, "NOT_FOUND", [f"unknown unit_id '{unit_id}'"])
        return with_atlas(request, view)

    @app.get("/map")
    def map_(request: Request, state: str | None = None, district: str | None = None,
             tier: Literal["A", "B", "C"] | None = None, target_year: int | None = Year):
        return with_atlas(request, lambda a: JSONResponse(a.geojson(a.units(state, district, tier, target_year))))

    @app.get("/codes")
    def codes():
        return {"category_codes": [{"category_code": i, "category": c} for c, i in CODES.items()]
                + [{"category_code": None, "category": None, "meaning": "no prediction (see status)"}],
                "tiers": TIERS, "disclaimer": P.NOT_OFFICIAL_V3}

    @app.get("/health")
    def health(request: Request):
        clf = request.app.state.classifier
        if clf is None:
            return JSONResponse({"status": "unavailable", "error": request.app.state.load_error}, status_code=503)
        return {"status": "ok", "model_version": clf.version, "model_sha256": clf.meta["model_sha256"],
                "features": len(clf.features), "classes": clf.classes, "states": clf.meta["scope"]["states"],
                "contract": P.CONTRACT}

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
            return P.respond(clf, payload)
        except P.InputError as e:
            return JSONResponse({"status": "INVALID_INPUT", "errors": e.errors}, status_code=422)

    return app


app = create_app()
