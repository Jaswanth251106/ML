"""AquaViz Model 3 — inference for the packaged H12 BLOCK packages (Level 5 v1; Level 7E v2).

Default package (Level 7E): models/model3_h12_v2 = persistence + change-risk score (``ClassifierV2``). The v1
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
import threading
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODEL_DIR_V1 = ROOT / "models" / "model3_h12_v1"
MODEL_DIR_V2 = ROOT / "models" / "model3_h12_v2"
MODEL_DIR = MODEL_DIR_V2                       # default package (Level 7E)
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


def load_classifier(model_dir: Path = MODEL_DIR):
    """Classifier (v1) or ClassifierV2 (Level 7E), chosen by metadata.json["package_type"]."""
    meta = json.loads((Path(model_dir) / "metadata.json").read_text(encoding="utf-8"))
    if meta.get("package_type") == "persistence_plus_change_risk":
        return ClassifierV2(model_dir)
    return Classifier(model_dir)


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
