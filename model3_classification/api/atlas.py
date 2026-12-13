"""Read-only unit views for the frontend (/units, /map, /codes). No model run for lists.

Category and status follow ClassifierV3.classify (persistence: the last four-class category published by the cutoff;
tested equal). The change risk is read from the frozen 2026 prediction carried in reports/aquaviz_units_v3.geojson;
it exists only for Tier A and target year 2026, and is never recomputed here without the environmental inputs.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from model3_classification.src import predict as P

FROZEN_YEAR = 2026                                # the only year with a frozen change risk (change_risk_2026)
CODES = {c: i for i, c in enumerate(P.FOUR_CLASSES)}
TIERS = {"A": "Certified unit polygon with groundwater station data. Category is the last published official "
              "category; a change-risk score is added (target year 2026 only).",
         "B": "Certified unit polygon, not enough station data. Category is the last published official category.",
         "C": "No certified unit polygon. Official history only, no prediction. Shown on the map by district."}


class Atlas:
    def __init__(self, clf: P.ClassifierV3, geo_dir: Path):
        def load(name):
            return json.loads((Path(geo_dir) / name).read_text(encoding="utf-8"))

        self.clf = clf
        self.index = load("aquaviz_unit_index_v3.json")           # unit_id -> [lat, lon, district feature | null]
        shapes = load("aquaviz_units_v3.geojson")["features"]
        self.geometry = {f["properties"]["unit_id"]: f["geometry"] for f in shapes}
        self.risk = {f["properties"]["unit_id"]: f["properties"]["change_risk_2026"] for f in shapes}
        self.districts = load("aquaviz_districts_tier_c.geojson")["features"]
        self.next_year = max(int(u["last_assessment_year"]) for u in clf.units.values()) + 1
        self.rows = lru_cache(maxsize=4)(self._rows)              # bounded: the year comes from the caller

    def row(self, u: dict, ty: int) -> dict:
        lat, lon, _ = self.index.get(u["unit_id"], (None, None, None))
        category = None
        if u["tier"] == "C":
            status = "OFFICIAL_HISTORY_ONLY"
        else:
            p = P.prior_at(u["history"] if u["prior_eligible"] == "True" else [], ty)
            if p["category"] in CODES:
                status, category = P.OK, p["category"]
            else:
                status = "ABSTAIN_SALINE_PRIOR" if p["published_category"] else P.ABSTAIN_PRIOR
        risk = self.risk.get(u["unit_id"]) if status == P.OK and u["tier"] == "A" and ty == FROZEN_YEAR else None
        return {"unit_id": u["unit_id"], "unit_name": u["unit_name"], "unit_type": u["unit_type"], "state": u["state"],
                "district_name": u["district_name"] or None, "latitude": lat, "longitude": lon, "tier": u["tier"],
                "category": category, "category_code": CODES.get(category), "status": status,
                "last_official_year": int(u["last_assessment_year"]), "change_risk": risk,
                "method": self.clf.meta["tiers"][u["tier"]]["method"],
                "provisional": not any(h[0] == ty for h in u["history"]), "disclaimer": P.NOT_OFFICIAL_V3}

    def _rows(self, ty: int) -> list[dict]:
        return [self.row(u, ty) for u in self.clf.units.values()]

    def units(self, state: str | None, district: str | None, tier: str | None, ty: int | None) -> list[dict]:
        def match(value, wanted):
            return not wanted or (value or "").casefold() == wanted.strip().casefold()

        return [r for r in self.rows(ty or self.next_year)
                if match(r["state"], state) and match(r["district_name"], district) and match(r["tier"], tier)]

    def geojson(self, rows: list[dict]) -> dict:
        """One feature per Tier A/B unit; one per district for Tier C, with its units in properties.units."""
        features, grouped = [], {}
        for r in rows:
            district = self.index.get(r["unit_id"], (None, None, None))[2]
            if district is not None:
                grouped.setdefault(district, []).append(r)
            elif r["unit_id"] in self.geometry:
                features.append({"type": "Feature", "geometry": self.geometry[r["unit_id"]], "properties": r})
        for i, members in sorted(grouped.items()):
            d = self.districts[i]
            name, state = d["properties"]["district"], d["properties"]["state"]
            lat, lon, _ = self.index[members[0]["unit_id"]]
            features.append({"type": "Feature", "geometry": d["geometry"], "properties": dict(
                members[0], unit_id=f"DISTRICT:{state}:{name}", unit_name=name, unit_type="DISTRICT", state=state,
                district_name=name, latitude=lat, longitude=lon,
                last_official_year=max(m["last_official_year"] for m in members), units=members)})
        return {"type": "FeatureCollection", "disclaimer": P.NOT_OFFICIAL_V3, "features": features}

    def detail(self, unit_id: str, ty: int | None) -> dict | None:
        u = self.clf.units.get(unit_id)
        if u is None:
            return None
        ty = ty or self.next_year
        response = self.clf.classify({"unit": {"unit_id": unit_id, "state": u["state"]}, "target_year": ty,
                                      "features": dict.fromkeys(self.clf.inputs) if u["tier"] == "A" else None})
        if u["tier"] == "A" and response["status"] == P.OK:
            # classify() had no environmental inputs: replace its risk with the frozen one (null outside 2026)
            pred, risk = response["prediction"], self.row(u, ty)["change_risk"]
            pred["change_risk"] = risk
            del pred["details"]["change_risk_model_probabilities"]
            pred["details"]["change_risk_source"] = (
                f"frozen {FROZEN_YEAR} prospective prediction" if risk is not None else
                "not available here: POST /classify with the environmental inputs")
            response["warnings"] = [w for w in response["warnings"] if not w.startswith("no environmental input")]
        history = [{"assessment_year": h[0], "category": h[1], "stage_of_extraction_pct": h[2],
                    "available_date": h[3]} for h in u["history"]]
        return {"response": response, "official_history": history}
