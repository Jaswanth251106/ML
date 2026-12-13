"""AquaViz Model 3 — inference for the packaged H12 packages (Level 5 v1; Level 7E v2; ALL-INDIA Level 5 v3).

Default package (ALL-INDIA Level 5): models/model3_allindia_v3 (``ClassifierV3``: persistence in Tiers A and B, Tier A
plus the rf|none change-risk score; Tier C official history only). ``respond(clf, payload)`` returns any package's result in the shared contract
docs/contracts/aquaviz_model_response_v1.json. v2 is SUPERSEDED but still loads.

Level 7E package (SUPERSEDED by v3): models/model3_h12_v2 = persistence + change-risk score (``ClassifierV2``). The v1
environmental classifier (models/model3_h12_v1, SUPERSEDED) still loads through ``Classifier``;
``load_classifier(model_dir)`` picks the class from metadata.json["package_type"].

v1 usage:

    from model3_classification.src.predict import classify
    classify({"geography": {"state": "Rajasthan", "block_lgd": "...", "district_lgd_code": "..."},
              "target_year": 2026,
              "features": {"gwl_manual_n_stations": 12, ..., "rf_wet_day_fraction": 0.21}})

The model and its metadata are loaded once per process (``get_classifier``). Input is validated strictly:
every feature named in metadata.json must be present (value a number or null), unknown keys are refused and
nothing is coerced from strings. Invalid input raises ``InputError`` (the API maps it to HTTP 422).

Abstain rules (no prediction is returned):
- ``ABSTAIN_OUT_OF_SCOPE``: the state is outside the pilot (Madhya Pradesh, Odisha, Rajasthan).
- ``ABSTAIN_INSUFFICIENT_DATA``: fewer features than the minimum in metadata.json["minimum_input"] — the same
  gate the training dataset (MANUAL_GE2) used to admit a BLOCK-year: at least one groundwater group (Manual or
  Telemetric) with >= 1 station and its four seasonal depth features, and >= 1 rainfall station with mean
  daily rainfall and wet-day fraction.

The output is a screening estimate, not an official CGWB/GEC assessment.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import threading
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODEL_DIR_V1 = ROOT / "models" / "model3_h12_v1"
MODEL_DIR_V2 = ROOT / "models" / "model3_h12_v2"
MODEL_DIR_V3 = ROOT / "models" / "model3_allindia_v3"
MODEL_DIR = MODEL_DIR_V3                       # default package (ALL-INDIA Level 5)
OK, ABSTAIN_DATA, ABSTAIN_SCOPE = "OK", "ABSTAIN_INSUFFICIENT_DATA", "ABSTAIN_OUT_OF_SCOPE"
GEO_KEYS = ("state", "block_lgd", "district_lgd_code", "block_name", "district_name")
TOP_KEYS = ("geography", "target_year", "features")
NOT_OFFICIAL = ("Screening estimate from environmental data only. It is not an official CGWB/GEC groundwater "
                "assessment and must not be used in place of one.")
NOT_OFFICIAL_V2 = ("Screening aid. The category returned is the last published official CGWB/GEC category "
                   "(persistence); the change-risk score is an unvalidated hint. This is not an official CGWB/GEC "
                   "groundwater assessment and must not be used in place of one.")
ABSTAIN_PRIOR = "ABSTAIN_NO_PUBLISHED_PRIOR"


class InputError(ValueError):
    """Invalid request. ``errors`` lists every problem found (not only the first)."""

    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def feature_window(target_year: int) -> dict:
    """ADR-0017 H12 contract: cutoff C(T) = 31 March T-1, look-back 1 April T-2 .. 31 March T-1."""
    return {"target_reference_date": date(target_year, 3, 31).isoformat(),
            "prediction_cutoff": date(target_year - 1, 3, 31).isoformat(),
            "feature_window_start": date(target_year - 2, 4, 1).isoformat(),
            "feature_window_end": date(target_year - 1, 3, 31).isoformat()}


def insufficient(features: dict, rule: dict) -> list[str]:
    """Reasons the minimum-input gate fails ([] = enough data). `features` is already validated."""
    def has(k):
        return features.get(k) is not None

    reasons = []
    groups_ok = []
    for g in rule["gwl_groups"]:
        n = features.get(g["count"])
        if n is not None and n >= 1 and all(has(k) for k in g["required"]):
            groups_ok.append(g["name"])
    if not groups_ok:
        reasons.append("no groundwater group has >= 1 station with all of its seasonal depth features "
                       "(" + "; ".join(f"{g['name']}: {g['count']} >= 1 and {', '.join(g['required'])}"
                                       for g in rule["gwl_groups"]) + ")")
    rf = rule["rainfall"]
    n = features.get(rf["count"])
    if not (n is not None and n >= 1 and all(has(k) for k in rf["required"])):
        reasons.append(f"rainfall needs {rf['count']} >= 1 and {', '.join(rf['required'])}")
    return reasons


class Classifier:
    """Model + metadata, loaded once. Thread-safe for prediction (scikit-learn predict is read-only)."""

    def __init__(self, model_dir: Path = MODEL_DIR_V1, verify_hash: bool = True):
        import joblib
        self.model_dir = Path(model_dir)
        self.meta = json.loads((self.model_dir / "metadata.json").read_text(encoding="utf-8"))
        path = self.model_dir / self.meta["model_file"]
        if verify_hash and sha256_file(path) != self.meta["model_sha256"]:
            raise RuntimeError(f"{path.name}: SHA-256 differs from metadata.json (model file changed?)")
        self.model = joblib.load(path)
        self.features = list(self.meta["feature_names"])
        self.classes = list(self.meta["class_order"])
        if [str(c) for c in self.model.classes_] != self.classes:
            raise RuntimeError(f"model classes {list(self.model.classes_)} != metadata class_order {self.classes}")
        self.version = self.meta["model_version"]

    # -- validation ---------------------------------------------------------------------------------------
    def validate(self, payload) -> tuple[dict, int, dict]:
        errs = []
        if not isinstance(payload, dict):
            raise InputError(["request body must be a JSON object with keys " + ", ".join(TOP_KEYS)])
        errs += [f"unknown top-level key '{k}'" for k in payload if k not in TOP_KEYS]
        geo = payload.get("geography")
        if not isinstance(geo, dict):
            errs.append("geography must be an object with at least 'state' and 'block_lgd'")
            geo = {}
        else:
            errs += [f"unknown geography key '{k}'" for k in geo if k not in GEO_KEYS]
            for k in ("state", "block_lgd"):
                if not isinstance(geo.get(k), str) or not geo.get(k).strip():
                    errs.append(f"geography.{k} must be a non-empty string")
            errs += [f"geography.{k} must be a string or null" for k in GEO_KEYS
                     if k in geo and geo[k] is not None and not isinstance(geo[k], str)]
        ty = payload.get("target_year")
        if not (isinstance(ty, int) and not isinstance(ty, bool) and 2000 <= ty <= 2100):
            errs.append("target_year must be an integer year (the assessment year T; features cover "
                        "1 April T-2 .. 31 March T-1)")
        feats = payload.get("features")
        if not isinstance(feats, dict):
            errs.append("features must be an object containing every feature name in metadata.json")
            feats = {}
        else:
            missing = [k for k in self.features if k not in feats]
            if missing:
                errs.append("missing feature names (send null when a value is unknown): " + ", ".join(missing))
            errs += [f"unknown feature '{k}' (not a model input)" for k in feats if k not in self.features]
            for k in self.features:
                if k not in feats or feats[k] is None:
                    continue
                v = feats[k]
                if not _is_number(v):
                    errs.append(f"feature {k} must be a number or null, got {type(v).__name__}")
                elif not math.isfinite(v):
                    errs.append(f"feature {k} must be finite")
                elif k in self.meta["count_features"] and (v < 0 or float(v) != int(v)):
                    errs.append(f"feature {k} is a station count and must be a non-negative integer")
        if errs:
            raise InputError(errs)
        return geo, ty, {k: (None if feats[k] is None else float(feats[k])) for k in self.features}

    # -- prediction ---------------------------------------------------------------------------------------
    def classify(self, payload) -> dict:
        geo, ty, feats = self.validate(payload)
        present = [k for k in self.features if feats[k] is not None]
        warnings = []
        out = {"status": OK, "geography": {k: geo[k] for k in GEO_KEYS if k in geo}, "target_year": ty,
               "prediction": None, "probabilities": None, "label_basis": self.meta["label_basis"],
               "data_period": feature_window(ty),
               "data_quality": {"coverage": {"features_present": len(present), "features_total": len(self.features),
                                             "fraction": round(len(present) / len(self.features), 4),
                                             "missing": [k for k in self.features if feats[k] is None]},
                                "warnings": warnings},
               "model_version": self.version, "disclaimer": NOT_OFFICIAL}
        if geo["state"] not in self.meta["scope"]["states"]:
            out["status"] = ABSTAIN_SCOPE
            warnings.append(f"state '{geo['state']}' is outside the pilot states "
                            f"({', '.join(self.meta['scope']['states'])})")
            return out
        reasons = insufficient(feats, self.meta["minimum_input"])
        if reasons:
            out["status"] = ABSTAIN_DATA
            warnings.extend(reasons)
            return out
        warnings.extend(self._warnings(geo["state"], ty, feats))
        import numpy as np
        x = np.array([[math.nan if feats[k] is None else feats[k] for k in self.features]], dtype=float)
        p = self.model.predict_proba(x)[0]
        out["prediction"] = self.classes[int(np.argmax(p))]
        out["probabilities"] = {c: round(float(v), 6) for c, v in zip(self.classes, p)}
        return out

    def _warnings(self, state: str, ty: int, feats: dict) -> list[str]:
        m, w = self.meta, []
        years = m["training"]["target_years"]
        if not (min(years) <= ty <= max(years) + 1):
            w.append(f"target_year {ty} is far from the training years {min(years)}-{max(years)}")
        classes_seen = m["training"]["classes_by_state"].get(state, {})
        absent = [c for c in self.classes if not classes_seen.get(c)]
        if absent:
            w.append(f"training data for {state} contain no {', '.join(absent)} rows; the model has never seen "
                     f"those classes in this state ({m['training']['rows_by_state'].get(state, 0)} training rows)")
        for k, (lo, hi) in m["feature_ranges"].items():
            v = feats.get(k)
            if v is not None and (v < lo or v > hi):
                w.append(f"{k}={v:g} is outside the training range [{lo:g}, {hi:g}]")
        return w


class ClassifierV2:
    """Level 7E package: persistence + change-risk score.

    Request: {"geography": {"state", "block_lgd", ...}, "target_year": T,
              "prior": {"category": one of the four classes, "assessment_year": int < T,
                        "available_date": "YYYY-MM-DD" <= C(T) = 31 March T-1} | null,
              "features": {every numeric feature in metadata.json: number | null}}
    The state is the state input; the prior category is the prior input. A prior published after C(T) is refused
    (ADR-0019 D1). Output ``prediction`` = the published prior; ``change_risk`` = P(category changes).
    """

    def __init__(self, model_dir: Path = MODEL_DIR_V2, verify_hash: bool = True):
        import sys
        import joblib
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))           # the model unpickles level7d_model.model_v2.TwoStageClassifier
        self.model_dir = Path(model_dir)
        self.meta = json.loads((self.model_dir / "metadata.json").read_text(encoding="utf-8"))
        if self.meta.get("package_type") != "persistence_plus_change_risk":
            raise RuntimeError("not a Level 7E persistence + change-risk package")
        path = self.model_dir / self.meta["model_file"]
        if verify_hash and sha256_file(path) != self.meta["model_sha256"]:
            raise RuntimeError(f"{path.name}: SHA-256 differs from metadata.json (model file changed?)")
        self.model = joblib.load(path)
        self.features = list(self.meta["feature_names"])
        self.numeric = list(self.meta["numeric_features"])
        self.classes = list(self.meta["class_order"])
        self.version = self.meta["model_version"]

    def validate(self, payload) -> tuple[dict, int, dict | None, dict]:
        errs = []
        if not isinstance(payload, dict):
            raise InputError(["request body must be a JSON object with keys geography, target_year, prior, features"])
        errs += [f"unknown top-level key '{k}'" for k in payload if k not in TOP_KEYS + ("prior",)]
        geo = payload.get("geography")
        if not isinstance(geo, dict):
            errs.append("geography must be an object with at least 'state' and 'block_lgd'")
            geo = {}
        else:
            errs += [f"unknown geography key '{k}'" for k in geo if k not in GEO_KEYS]
            for k in ("state", "block_lgd"):
                if not isinstance(geo.get(k), str) or not geo.get(k).strip():
                    errs.append(f"geography.{k} must be a non-empty string")
        ty = payload.get("target_year")
        ty_ok = isinstance(ty, int) and not isinstance(ty, bool) and 2000 <= ty <= 2100
        if not ty_ok:
            errs.append("target_year must be an integer year T (cutoff C(T) = 31 March T-1)")
        if "prior" not in payload:
            errs.append("prior is required: the last published official category {category, assessment_year, "
                        "available_date}, or null when none was published by C(T)")
        prior = payload.get("prior")
        if prior is not None:
            if not isinstance(prior, dict) or set(prior) != {"category", "assessment_year", "available_date"}:
                errs.append("prior must be null or an object with exactly category, assessment_year, available_date")
            else:
                if prior["category"] not in self.classes:
                    errs.append(f"prior.category must be one of {', '.join(self.classes)}")
                ay = prior["assessment_year"]
                if not (isinstance(ay, int) and not isinstance(ay, bool)) or (ty_ok and ay >= ty):
                    errs.append("prior.assessment_year must be an integer earlier than target_year")
                try:
                    d = date.fromisoformat(prior["available_date"])
                    if ty_ok and d > date(ty - 1, 3, 31):
                        errs.append(f"prior.available_date {d} is after the cutoff C(T) = {ty - 1}-03-31: "
                                    "it was not published in time and may not be used (ADR-0019 D1)")
                except (TypeError, ValueError):
                    errs.append("prior.available_date must be an ISO date YYYY-MM-DD")
        feats = payload.get("features")
        if not isinstance(feats, dict):
            errs.append("features must be an object containing every numeric feature name in metadata.json")
            feats = {}
        else:
            missing = [k for k in self.numeric if k not in feats]
            if missing:
                errs.append("missing feature names (send null when a value is unknown): " + ", ".join(missing))
            errs += [f"unknown feature '{k}' (not a model input)" for k in feats if k not in self.numeric]
            for k in self.numeric:
                v = feats.get(k)
                if v is None:
                    continue
                if not _is_number(v):
                    errs.append(f"feature {k} must be a number or null, got {type(v).__name__}")
                elif not math.isfinite(v):
                    errs.append(f"feature {k} must be finite")
        if errs:
            raise InputError(errs)
        return geo, ty, prior, {k: (None if feats[k] is None else float(feats[k])) for k in self.numeric}

    def classify(self, payload) -> dict:
        geo, ty, prior, feats = self.validate(payload)
        present = [k for k in self.numeric if feats[k] is not None]
        warnings = []
        out = {"status": OK, "geography": {k: geo[k] for k in GEO_KEYS if k in geo}, "target_year": ty,
               "prediction": None, "method": "persistence", "prior": prior, "change_risk": None,
               "most_likely_class_if_changed": None, "label_basis": self.meta["label_basis"],
               "data_period": feature_window(ty),
               "data_quality": {"coverage": {"features_present": len(present), "features_total": len(self.numeric),
                                             "fraction": round(len(present) / len(self.numeric), 4),
                                             "missing": [k for k in self.numeric if feats[k] is None]},
                                "warnings": warnings},
               "model_version": self.version, "disclaimer": NOT_OFFICIAL_V2}
        if geo["state"] not in self.meta["scope"]["states"]:
            out["status"] = ABSTAIN_SCOPE
            warnings.append(f"state '{geo['state']}' is outside the pilot states "
                            f"({', '.join(self.meta['scope']['states'])})")
            return out
        if prior is None:
            out["status"] = ABSTAIN_PRIOR
            warnings.append("no official category was published by the cutoff: this package returns only the "
                            "published category and does not guess one")
            return out
        import numpy as np
        import pandas as pd
        row = {c: (prior["category"] if c == "prior_published_category" else geo["state"]
                   if c == "state_categorical" else (np.nan if feats[c] is None else feats[c]))
               for c in self.features}
        x = pd.DataFrame([row], columns=self.features)
        for c in self.numeric:
            x[c] = x[c].astype(float)
        risk = float(self.model.p_change(x)[0])
        p2 = self.model._p2(x)[0].copy()
        p2[self.classes.index(prior["category"])] = -1.0
        out["prediction"] = prior["category"]
        out["change_risk"] = round(risk, 6)
        out["most_likely_class_if_changed"] = self.classes[int(np.argmax(p2))]
        if not present:
            warnings.append("no numeric feature supplied: the change-risk score rests on the prior and state only")
        for k, (lo, hi) in self.meta["feature_ranges"].items():
            v = feats.get(k)
            if v is not None and (v < lo or v > hi):
                warnings.append(f"{k}={v:g} is outside the training range [{lo:g}, {hi:g}]")
        warnings.append("change_risk is unvalidated as a ranking score (Level 7D: 0 of 13 development changes found)")
        return out


CONTRACT = "aquaviz_model_response_v1"            # docs/contracts/aquaviz_model_response_v1.json
FOUR_CLASSES = ("Safe", "Semi-Critical", "Critical", "Over-Exploited")
FORBIDDEN_INPUT = re.compile(r"soe|stage|categor|official|extraction|recharge|resource|draft|label|future|prior",
                             re.I)
NOT_OFFICIAL_V3 = ("Screening estimate, not an official CGWB/GEC groundwater assessment, and must not be used in "
                   "place of one. Official categories come only from the CGWB/GEC Dynamic Ground Water Resources "
                   "assessments.")


def _period(ty: int | None) -> dict:
    if ty is None:
        return {"start": None, "end": None, "cutoff": None}
    w = feature_window(ty)
    return {"start": w["feature_window_start"], "end": w["feature_window_end"], "cutoff": w["prediction_cutoff"]}


def _confidence(p: float | None, basis: str) -> dict:
    if p is None:
        return {"level": "none", "score": None, "basis": basis}
    return {"level": "high" if p >= 0.8 else "medium" if p >= 0.6 else "low", "score": round(p, 6), "basis": basis}


def to_response(out: dict, clf) -> dict:
    """A v1 / v2 classify() result in the shared contract (the package's own fields go to prediction.details)."""
    geo = out.get("geography", {})
    ok = out["status"] == OK
    probs = out.get("probabilities")
    method = out.get("method") or "random_forest"
    pred = None
    if ok:
        pred = {"kind": "category", "value": out["prediction"], "classes": list(clf.classes),
                "probabilities": probs, "change_risk": out.get("change_risk"),
                "details": {k: out[k] for k in ("prior", "most_likely_class_if_changed", "label_basis") if k in out}}
    return {"contract_version": CONTRACT, "status": out["status"],
            "unit": {"unit_id": geo.get("block_lgd"), "unit_id_type": "LGD_BLOCK", "state": geo.get("state") or "?",
                     "district_lgd_code": geo.get("district_lgd_code"), "district_name": geo.get("district_name"),
                     "unit_name": geo.get("block_name"), "unit_type": "BLOCK"},
            "model": {"family": "classification", "name": "aquaviz-model3", "version": out["model_version"],
                      "method": method},
            "tier": None, "target": {"kind": "assessment_year", "value": out["target_year"]}, "prediction": pred,
            "confidence": _confidence(max(probs.values()) if ok and probs else None,
                                      "maximum class probability (uncalibrated)" if probs else
                                      "persistence: no probability"),
            "data_period": _period(out["target_year"]),
            "warnings": list(out.get("data_quality", {}).get("warnings", [])), "disclaimer": out["disclaimer"]}


def prior_at(history: list, ty: int) -> dict:
    """ADR-0020 section 3 priors at C(T), from [(year, category, soe | None, availability ISO | None)].
    Same rule as allindia_l2.rules.prior_features (tested equal), except the 2026-12-12 operator ruling: a prior
    published as Saline (or any non-four-class value) is no four-class prior, so its category is MISSING.
    A* = latest year < T available <= C(T)."""
    c = date(ty - 1, 3, 31)
    ok = sorted((h for h in history if h[0] < ty and h[3] and date.fromisoformat(h[3]) <= c), key=lambda h: h[0])
    if not ok:
        return {"category": "MISSING", "soe": None, "distance": None, "change": None, "year": None, "available": None,
                "published_category": None}
    a, b = ok[-1], (ok[-2] if len(ok) > 1 else None)
    dist = None if a[2] is None else a[2] - min((70.0, 90.0, 100.0), key=lambda x: (abs(a[2] - x), x))
    ch = a[2] - b[2] if b and a[2] is not None and b[2] is not None else None
    cat = a[1] if a[1] in FOUR_CLASSES else "MISSING"
    return {"category": cat, "soe": a[2], "distance": dist, "change": ch, "year": a[0], "available": a[3],
            "published_category": a[1]}


class ClassifierV3:
    """ALL-INDIA v3 package (ADR-0020): one method per tier.

    Request: {"unit": {"unit_id": "LGD_BLOCK:1234" (as in units.csv), "state": "..."}, "target_year": T,
              "features": {environmental input: number | null}}   (features required for Tier A only)
    - Tier A: persistence (the last four-class category published by C(T)) plus the change-risk score
      1 - P(prior class) of the Level 4 rf|none model, which lost to persistence on the 2025 test (operator
      decision 2026-12-12, post hoc). The published priors are looked up by the server at C(T).
    - Tier B: persistence; no gridded model beat it (Level 4 selection for Tier B).
    - Tier C: official history only; no evaluated model (no certified unit polygons, ADR-0020 section 5).
    A Saline prior is no four-class prior (operator ruling 2026-12-12): Tiers A/B then abstain.
    Any input named like a target-year figure (SoE, stage, category, extraction, recharge, resource, official, prior)
    is refused: the published priors come from the server's official history, never from the caller.
    """

    def __init__(self, model_dir: Path = None, verify_hash: bool = True):
        import csv
        import joblib
        self.model_dir = Path(model_dir or MODEL_DIR_V3)
        self.meta = json.loads((self.model_dir / "metadata.json").read_text(encoding="utf-8"))
        if self.meta.get("package_type") != "allindia_tiered_v3":
            raise RuntimeError("not an ALL-INDIA v3 tiered package")
        a = self.meta["tiers"]["A"]
        for f, h in ((a["model_file"], a["model_sha256"]), (self.meta["units_file"], self.meta["units_sha256"])):
            if verify_hash and sha256_file(self.model_dir / f) != h:
                raise RuntimeError(f"{f}: SHA-256 differs from metadata.json (file changed?)")
        self.model = joblib.load(self.model_dir / a["model_file"])
        self.classes = list(self.meta["class_order"])
        if [str(c) for c in self.model.classes_] != list(a["classes"]):
            raise RuntimeError("Tier A model classes differ from metadata.json")
        self.features = list(a["features"])
        self.inputs = list(a["environmental_inputs"])
        self.version = self.meta["model_version"]
        with open(self.model_dir / self.meta["units_file"], encoding="utf-8", newline="") as f:
            self.units = {r["unit_id"]: dict(r, history=[tuple(h) for h in json.loads(r["history"])])
                          for r in csv.DictReader(f)}

    def validate(self, payload) -> tuple[dict, int, dict | None]:
        errs = []
        if not isinstance(payload, dict):
            raise InputError(["request body must be a JSON object with keys unit, target_year, features"])
        names = list(payload) + list(payload.get("unit") or {} if isinstance(payload.get("unit"), dict) else []) + \
            list(payload.get("features") or {} if isinstance(payload.get("features"), dict) else [])
        bad = sorted({k for k in names if k not in ("unit", "unit_id", "features") and FORBIDDEN_INPUT.search(k)})
        if bad:
            errs.append("refused input(s) " + ", ".join(bad) + ": target-year SoE, category or other official "
                        "figures are never inputs (ADR-0020 section 4); the published prior is looked up by the server")
        errs += [f"unknown top-level key '{k}'" for k in payload if k not in ("unit", "target_year", "features")
                 and k not in bad]
        unit = payload.get("unit")
        if not isinstance(unit, dict) or not isinstance(unit.get("unit_id"), str) or not unit["unit_id"].strip() \
                or not isinstance(unit.get("state"), str) or not unit["state"].strip():
            errs.append("unit must be an object with non-empty strings unit_id (e.g. LGD_BLOCK:1234) and state")
            unit = {}
        else:
            errs += [f"unknown unit key '{k}'" for k in unit if k not in ("unit_id", "state") and k not in bad]
        ty = payload.get("target_year")
        if not (isinstance(ty, int) and not isinstance(ty, bool) and 2000 <= ty <= 2100):
            errs.append("target_year must be an integer year T (cutoff C(T) = 31 March T-1)")
        feats = payload.get("features")
        if feats is not None:
            if not isinstance(feats, dict):
                errs.append("features must be an object or null")
                feats = None
            else:
                errs += [f"unknown feature '{k}' (not a model input)" for k in feats if k not in self.inputs
                         and k not in bad]
                for k in self.inputs:
                    v = feats.get(k)
                    if v is None:
                        continue
                    if not _is_number(v):
                        errs.append(f"feature {k} must be a number or null, got {type(v).__name__}")
                    elif not math.isfinite(v):
                        errs.append(f"feature {k} must be finite")
        u = self.units.get(unit.get("unit_id")) if unit else None
        if u and u["state"] != unit["state"]:
            errs.append(f"unit {unit['unit_id']} is in {u['state']}, not {unit['state']}")
        if u and u["tier"] == "A" and feats is None:
            errs.append("features are required for a Tier A unit (send every environmental input, null when unknown)")
        if u and u["tier"] == "A" and feats is not None:
            missing = [k for k in self.inputs if k not in feats]
            if missing:
                errs.append("missing feature names (send null when a value is unknown): " + ", ".join(missing))
        if errs:
            raise InputError(errs)
        return unit, ty, feats

    def classify(self, payload) -> dict:
        unit, ty, feats = self.validate(payload)
        u = self.units.get(unit["unit_id"])
        warnings = []
        out = {"contract_version": CONTRACT, "status": OK,
               "unit": {"unit_id": unit["unit_id"], "unit_id_type": (u or {}).get("unit_id_type") or None,
                        "state": unit["state"], "district_lgd_code": (u or {}).get("district_lgd_code") or None,
                        "district_name": (u or {}).get("district_name") or None,
                        "unit_name": (u or {}).get("unit_name") or None,
                        "unit_type": (u or {}).get("unit_type") or None},
               "model": {"family": "classification", "name": "aquaviz-model3-allindia", "version": self.version,
                         "method": None},
               "tier": (u or {}).get("tier"), "target": {"kind": "assessment_year", "value": ty},
               "prediction": None, "confidence": _confidence(None, ""), "data_period": _period(ty),
               "warnings": warnings, "disclaimer": NOT_OFFICIAL_V3}
        if u is None:
            out.update(status="ABSTAIN_UNKNOWN_UNIT", tier=None)
            out["model"]["method"] = "none"
            out["confidence"]["basis"] = "unit not in the v3 unit registry"
            warnings.append(f"unit {unit['unit_id']} is not in the v3 unit registry (units.csv)")
            return out
        p = prior_at(u["history"] if u["prior_eligible"] == "True" else [], ty)   # LGD identity only (L2 rule)
        tr = self.meta["training"]["target_years"]
        if not min(tr) <= ty <= max(tr) + 2:
            warnings.append(f"target_year {ty} is outside the training years {min(tr)}-{max(tr)} (+2)")
        if u["tier"] == "C":
            out["status"] = "OFFICIAL_HISTORY_ONLY"
            out["model"]["method"] = "official_history"
            out["confidence"]["basis"] = "no evaluated model: ADR-0020 Tier C (no certified assessment-unit polygons)"
            warnings.append(self.meta["tiers"]["C"]["statement"])
            out["prediction"] = {"kind": "category", "value": None, "classes": self.classes,
                                 "details": {"reason": self.meta["tiers"]["C"]["reason"],
                                             "official_history": [{"assessment_year": h[0], "category": h[1],
                                                                   "available_date": h[3]} for h in u["history"]],
                                             "published_by_cutoff": p["category"] if p["year"] else None}}
            return out
        # Tiers A and B: the prediction is the last published four-class category (persistence). Tier A adds the
        # rf|none change-risk score (operator decision 2026-12-12, post hoc, after the 2025 test; metadata.json).
        t = self.meta["tiers"][u["tier"]]
        out["model"]["method"] = t["method"]
        warnings.append(t["statement"])
        if p["category"] not in self.classes:
            cut = date(ty - 1, 3, 31)
            if p["published_category"]:          # a prior exists but is not four-class: Saline (operator ruling)
                out["status"] = "ABSTAIN_SALINE_PRIOR"
                out["confidence"]["basis"] = "no prediction: the last published assessment is Saline, not a four-class category"
                warnings.append(f"ABSTAIN_SALINE_PRIOR: the last assessment published by {cut} ({p['year']}) is "
                                f"'{p['published_category']}'. Saline is not one of the four GEC classes, so there is "
                                "no category to carry forward (operator ruling 2026-12-12); no prediction is made")
            else:
                out["status"] = "ABSTAIN_NO_PUBLISHED_PRIOR"
                out["confidence"]["basis"] = "persistence needs a four-class category published by the cutoff"
                warnings.append(f"no category was published by {cut}, so there is nothing to carry forward")
            return out
        details = {"prior_category": p["category"], "prior_assessment_year": p["year"],
                   "prior_available_date": p["available"], "reason": t["reason"]}
        risk = None
        if u["tier"] == "A":
            probs = self._model_probabilities(u, p, feats or {})
            risk = round(1 - probs[p["category"]], 6)
            cr = t["change_risk"]
            details.update({"change_risk_model": cr["model"], "change_risk_basis": cr["basis"],
                            "change_risk_evidence": cr["evidence"], "change_risk_model_probabilities": probs})
            if not any((feats or {}).get(k) is not None for k in self.inputs):
                warnings.append("no environmental input supplied: the change risk rests on the published prior and state")
        out["prediction"] = {"kind": "category", "value": p["category"], "classes": self.classes,
                             "probabilities": None, "change_risk": risk, "details": details}
        out["confidence"] = _confidence(None, t["reason"])
        return out

    def _model_probabilities(self, u: dict, p: dict, feats: dict) -> dict:
        """Tier A rf|none class probabilities (used only for the change risk 1 - P(prior class))."""
        import numpy as np
        import pandas as pd
        row = {c: np.nan for c in self.features}
        row.update({k: (np.nan if feats.get(k) is None else float(feats[k])) for k in self.inputs})
        row.update({"prior_published_category": p["category"], "state_categorical": u["state"],
                    "prior_published_soe_pct": np.nan if p["soe"] is None else p["soe"],
                    "prior_distance_to_boundary_pct": np.nan if p["distance"] is None else p["distance"],
                    "prior_soe_change_pct": np.nan if p["change"] is None else p["change"]})
        x = pd.DataFrame([row], columns=self.features)
        for c in self.features:
            if c not in ("prior_published_category", "state_categorical"):
                x[c] = x[c].astype(float)
        pr = self.model.predict_proba(x)[0]
        cls = [str(c) for c in self.model.classes_]
        return {c: round(float(pr[cls.index(c)]), 6) if c in cls else 0.0 for c in self.classes}


def load_classifier(model_dir: Path = MODEL_DIR):
    """Classifier (v1), ClassifierV2 (Level 7E) or ClassifierV3 (ALL-INDIA v3), by metadata.json["package_type"]."""
    meta = json.loads((Path(model_dir) / "metadata.json").read_text(encoding="utf-8"))
    if meta.get("package_type") == "allindia_tiered_v3":
        return ClassifierV3(model_dir)
    if meta.get("package_type") == "persistence_plus_change_risk":
        return ClassifierV2(model_dir)
    return Classifier(model_dir)


def respond(clf, payload) -> dict:
    """classify() in the shared response contract, whatever the package."""
    out = clf.classify(payload)
    return out if isinstance(clf, ClassifierV3) else to_response(out, clf)


_LOCK = threading.Lock()
_CLASSIFIER = None


def get_classifier():
    """The process-wide default package (v2), loaded on first use."""
    global _CLASSIFIER
    with _LOCK:
        if _CLASSIFIER is None:
            _CLASSIFIER = load_classifier(MODEL_DIR)
        return _CLASSIFIER


def classify(payload) -> dict:
    return get_classifier().classify(payload)


def main(argv=None) -> int:
    import argparse
    import sys
    ap = argparse.ArgumentParser(description="Classify one BLOCK-year from a JSON request file (default package v2).")
    ap.add_argument("request", help="JSON file with geography, target_year and features")
    a = ap.parse_args(argv)
    try:
        print(json.dumps(classify(json.loads(Path(a.request).read_text(encoding="utf-8"))), indent=1))
    except InputError as e:
        print(json.dumps({"status": "INVALID_INPUT", "errors": e.errors}, indent=1), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
