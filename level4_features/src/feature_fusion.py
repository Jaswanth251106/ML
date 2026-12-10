"""Feature fusion: groundwater + rainfall + ET features for one label row at its cutoff.

Unit-level features come only from stations assigned to the unit polygon (INSIDE). District-context features
(``ctx_district_*``) come from stations with district membership (polygon, or the certified request-district
crosswalk for stations without coordinates) and from district ET. A firka or other unit without polygon gets
district context only; district values are never copied into unit-level columns, and no district label is ever
derived from unit labels.
"""
from __future__ import annotations

from datetime import date

from .evapotranspiration_features import et_features
from .groundwater_features import gw_features
from .rainfall_features import rain_features

QUALITY_SUFFIXES = ("_semantics_status", "_refused_after_cutoff", "_station_count", "_stations", "_observation_count",
                    "_months_observed", "_coverage_ratio", "_missing_months", "_missing_days_365d",
                    "_days_observed_365d", "_trend_window_months", "_anomaly_status", "_anomaly_pct", "_unit",
                    "_stations_used")


def is_predictor(col: str) -> bool:
    return col.startswith(("gwl_", "rain_", "ctx_district_")) and not col.endswith(QUALITY_SUFFIXES)


class FeatureContext:
    def __init__(self, cfg: dict, gw_series: dict, rain_series: dict, et_series: dict,
                 gw_block: dict, gw_district: dict, rain_block: dict, rain_district: dict):
        self.cfg = cfg
        self.gw, self.rain, self.et = gw_series, rain_series, et_series
        self.gw_block, self.gw_district = gw_block, gw_district
        self.rain_block, self.rain_district = rain_block, rain_district
        gp = cfg["groundwater_processing"]
        self.primary = gp["primary_mode"]
        self.modes = [self.primary] + sorted({"manual", "telemetric"} - {self.primary})
        if gp["mode_policy"] != "separate":
            raise ValueError("only mode_policy 'separate' is implemented; combining modes needs both semantics "
                             "VERIFIED to the same quantity and a documented rule")
        self._cache: dict = {}

    def _gw(self, stations: list[str], cutoff: date, strict: bool, base: str) -> dict:
        out = {}
        for m in self.modes:
            st = [s for s in stations if s.rsplit("|", 1)[-1] == m]
            prefix = base if m == self.primary else f"{base}_{m}"
            out.update(gw_features(self.gw, st, cutoff, self.cfg, strict, prefix=prefix))
        return out

    def _cached(self, key, fn):
        if key not in self._cache:
            self._cache[key] = fn()
        return self._cache[key]

    def unit(self, block_code: str | None, cutoff: date, strict: bool) -> dict:
        def f():
            gws = self.gw_block.get(block_code, []) if block_code else []
            rs = self.rain_block.get(block_code, []) if block_code else []
            return {**self._gw(gws, cutoff, strict, "gwl"),
                    **rain_features(self.rain, rs, cutoff, self.cfg, strict, prefix="rain"),
                    "gwl_stations_used": ";".join(gws), "rain_stations_used": ";".join(rs)}
        return dict(self._cached(("unit", block_code, cutoff, strict), f))

    def district(self, district_code: str | None, cutoff: date, strict: bool) -> dict:
        def f():
            gws = self.gw_district.get(district_code, []) if district_code else []
            rs = self.rain_district.get(district_code, []) if district_code else []
            out = {**self._gw(gws, cutoff, strict, "ctx_district_gwl"),
                   **rain_features(self.rain, rs, cutoff, self.cfg, strict, prefix="ctx_district_rain"),
                   **et_features(self.et.get(district_code) if district_code else None, cutoff, self.cfg)}
            return out
        return dict(self._cached(("district", district_code, cutoff, strict), f))

    def row(self, block_code: str | None, district_code: str | None, cutoff: date, strict: bool) -> dict:
        return {**self.unit(block_code, cutoff, strict), **self.district(district_code, cutoff, strict)}
