"""AquaViz Model 3 — inference for the packaged H12 BLOCK classifier (Level 5).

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
MODEL_DIR = ROOT / "models" / "model3_h12_v1"
OK, ABSTAIN_DATA, ABSTAIN_SCOPE = "OK", "ABSTAIN_INSUFFICIENT_DATA", "ABSTAIN_OUT_OF_SCOPE"
GEO_KEYS = ("state", "block_lgd", "district_lgd_code", "block_name", "district_name")
TOP_KEYS = ("geography", "target_year", "features")
NOT_OFFICIAL = ("Screening estimate from environmental data only. It is not an official CGWB/GEC groundwater "
                "assessment and must not be used in place of one.")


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

    def __init__(self, model_dir: Path = MODEL_DIR, verify_hash: bool = True):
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


_LOCK = threading.Lock()
_CLASSIFIER: Classifier | None = None


def get_classifier() -> Classifier:
    """The process-wide classifier, loaded on first use."""
    global _CLASSIFIER
    with _LOCK:
        if _CLASSIFIER is None:
            _CLASSIFIER = Classifier()
        return _CLASSIFIER


def classify(payload) -> dict:
    return get_classifier().classify(payload)


def main(argv=None) -> int:
    import argparse
    import sys
    ap = argparse.ArgumentParser(description="Classify one BLOCK-year from a JSON request file.")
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
