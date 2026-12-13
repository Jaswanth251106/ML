# AquaViz API guide for the frontend

Base URL: `https://<HF_USER>-<SPACE_NAME>.hf.space` (replace with the real Space address).
Local: `http://127.0.0.1:7860`. Interactive docs: `<BASE_URL>/docs`.

**Every result is a screening estimate, not an official CGWB/GEC assessment. Show the `disclaimer` text in the app.**

No login and no API key. All answers are JSON. The API sends no colours: choose your own.

## Code table

| `category_code` | `category` |
|---|---|
| 0 | Safe |
| 1 | Semi-Critical |
| 2 | Critical |
| 3 | Over-Exploited |
| null | no prediction (read `status`) |

| `tier` | Meaning |
|---|---|
| A | Unit map and station data. Last published category, plus a change risk (2026 only). |
| B | Unit map, not enough station data. Last published category. |
| C | No unit map. Official history only, no prediction. Shown by district on the map. |

| `status` | Meaning |
|---|---|
| `OK` | A category is given. |
| `OFFICIAL_HISTORY_ONLY` | Tier C. Call `/units/{unit_id}` to see the official history. |
| `ABSTAIN_SALINE_PRIOR` | Last official result was "Saline", which is not one of the four classes. |
| `ABSTAIN_NO_PUBLISHED_PRIOR` | No official category was published in time. |
| `ABSTAIN_UNKNOWN_UNIT` | Only from `POST /classify`: the unit id does not exist. |

## Fields you should understand

- `target_year`: the assessment year. Default is the next one (2026).
- `category`: the last official category that was **published by 31 March of the year before** `target_year`.
  For 2026 this is normally the 2024 assessment, because the 2025 one was published later.
- `last_official_year`: the newest official assessment we hold for the unit (in `official_history`).
  Its category can differ from `category` (see the line above).
- `change_risk`: 0 to 1, a hint that the category may change. Tier A and 2026 only, otherwise null.
  It is not calibrated: do not show it as a probability in percent.
- `provisional`: true when there is no official result yet for `target_year`.
- `latitude`, `longitude`: centre of the unit (Tier C: centre of the district). Null for 18 Tier C units whose
  district could not be matched.

## GET /units

Query (all optional): `state`, `district` (exact name, any letter case), `tier` (`A`, `B`, `C`), `target_year`.
Without filters you get all 6,754 units (about 3.7 MB before gzip). An unknown state gives `[]`.

`GET /units?state=Bihar&district=Araria&tier=A` returns a list:

```json
[
  {
    "unit_id": "LGD_BLOCK:1624",
    "unit_name": "ARARIA",
    "unit_type": "BLOCK",
    "state": "Bihar",
    "district_name": "ARARIA",
    "latitude": 26.1462,
    "longitude": 87.4683,
    "tier": "A",
    "category": "Safe",
    "category_code": 0,
    "status": "OK",
    "last_official_year": 2025,
    "change_risk": 0.0816,
    "method": "persistence_plus_change_risk",
    "provisional": true,
    "disclaimer": "Screening estimate, not an official CGWB/GEC groundwater assessment, ..."
  }
]
```

## GET /units/{unit_id}

One unit: `response` (the `aquaviz_model_response_v1` contract) and `official_history`. Query: `target_year`.
URL-encode the id (some ids look like `RECORD:CGWB-BLOCK-2025:p1:l11`).

`GET /units/LGD_BLOCK:1624` (shortened):

```json
{
  "response": {
    "contract_version": "aquaviz_model_response_v1",
    "status": "OK",
    "unit": {"unit_id": "LGD_BLOCK:1624", "unit_id_type": "LGD_BLOCK", "state": "Bihar",
             "district_lgd_code": "188", "district_name": "ARARIA", "unit_name": "ARARIA", "unit_type": "BLOCK"},
    "model": {"family": "classification", "name": "aquaviz-model3-allindia",
              "version": "classification-allindia-v3", "method": "persistence_plus_change_risk"},
    "tier": "A",
    "target": {"kind": "assessment_year", "value": 2026},
    "prediction": {"kind": "category", "value": "Safe",
                   "classes": ["Safe", "Semi-Critical", "Critical", "Over-Exploited"],
                   "probabilities": null, "change_risk": 0.0816,
                   "details": {"prior_category": "Safe", "prior_assessment_year": 2024,
                               "prior_available_date": "2025-01-10"}},
    "confidence": {"level": "none", "score": null, "basis": "persistence (last published category); ..."},
    "data_period": {"start": "2024-04-01", "end": "2025-03-31", "cutoff": "2025-03-31"},
    "warnings": ["Prediction = the last published official category (persistence), ..."],
    "disclaimer": "Screening estimate, not an official CGWB/GEC groundwater assessment, ..."
  },
  "official_history": [
    {"assessment_year": 2024, "category": "Safe", "stage_of_extraction_pct": null, "available_date": "2025-01-10"},
    {"assessment_year": 2025, "category": "Safe", "stage_of_extraction_pct": null, "available_date": "2026-01-02"}
  ]
}
```

For Tier C, `response.status` is `OFFICIAL_HISTORY_ONLY` and `prediction.value` is null.

Unknown id (404):

```json
{"status": "NOT_FOUND", "errors": ["unknown unit_id 'LGD_BLOCK:0'"]}
```

## GET /map

GeoJSON with simplified polygons. Same query parameters as `/units`. All India is about 10 MB before gzip,
so ask for one state when you can.

- Tier A and B: one feature per unit. `properties` = the same fields as `/units`.
- Tier C: one feature per **district**. `unit_type` is `DISTRICT`, `unit_id` is `DISTRICT:<state>:<district>`
  (not valid for `/units/{unit_id}`), `category` is null, and `properties.units` lists the units in it.
- A district shape can cover the same area as some Tier A/B unit shapes. Draw Tier C **first** (at the bottom).

`GET /map?state=Bihar&district=Araria`:

```json
{
  "type": "FeatureCollection",
  "disclaimer": "Screening estimate, ...",
  "features": [
    {"type": "Feature",
     "geometry": {"type": "Polygon", "coordinates": [[[87.4558, 26.3335], [87.4615, 26.3348], "..."]]},
     "properties": {"unit_id": "LGD_BLOCK:1624", "category": "Safe", "category_code": 0, "...": "..."}}
  ]
}
```

GeoJSON coordinates are `[longitude, latitude]`. `geometry.type` is `Polygon` or `MultiPolygon`.

## GET /codes

```json
{
  "category_codes": [
    {"category_code": 0, "category": "Safe"},
    {"category_code": 1, "category": "Semi-Critical"},
    {"category_code": 2, "category": "Critical"},
    {"category_code": 3, "category": "Over-Exploited"},
    {"category_code": null, "category": null, "meaning": "no prediction (see status)"}
  ],
  "tiers": {"A": "...", "B": "...", "C": "..."},
  "disclaimer": "Screening estimate, ..."
}
```

## GET /health

```json
{"status": "ok", "model_version": "classification-allindia-v3", "model_sha256": "5c6d...", "features": 35,
 "classes": ["Safe", "Semi-Critical", "Critical", "Over-Exploited"], "states": ["..."],
 "contract": "aquaviz_model_response_v1"}
```

503 means the model did not load.

## POST /classify

Most screens do not need it; use `/units`. It runs the model for one unit.

```http
POST /classify
Content-Type: application/json

{"unit": {"unit_id": "LGD_BLOCK:6494", "state": "Andaman And Nicobar Islands"}, "target_year": 2026}
```

Response (shortened): `{"status": "OK", "tier": "B", "prediction": {"value": "Safe", "change_risk": null}, ...}`,
in the same shape as `response` above.

For a **Tier A** unit you must also send `features`, an object with every environmental input (number or null).
Without it you get 422. Do not send any official value (category, stage of extraction); it is refused.

## Errors

| HTTP | Body | When |
|---|---|---|
| 404 | `{"status": "NOT_FOUND", "errors": [...]}` | unknown `unit_id` |
| 422 | `{"status": "INVALID_INPUT", "errors": [...]}` | bad query value or bad body |
| 503 | `{"status": "unavailable", "error": "..."}` | model not loaded |

A free Space sleeps when unused, so the first request can take a while. Use a long timeout.

## Dart example (Dio)

```dart
import 'package:dio/dio.dart';

final dio = Dio(BaseOptions(
  baseUrl: 'https://<HF_USER>-<SPACE_NAME>.hf.space',
  connectTimeout: const Duration(seconds: 60),
  receiveTimeout: const Duration(seconds: 60),
));

Future<List<Map<String, dynamic>>> fetchUnits({String? state, String? tier}) async {
  final res = await dio.get<List<dynamic>>('/units', queryParameters: {
    if (state != null) 'state': state,
    if (tier != null) 'tier': tier,
  });
  return res.data!.cast<Map<String, dynamic>>();
}

Future<void> main() async {
  try {
    for (final u in await fetchUnits(state: 'Bihar', tier: 'A')) {
      print('${u['unit_name']}: ${u['category'] ?? u['status']}');
    }
  } on DioException catch (e) {
    print('API error ${e.response?.statusCode}: ${e.response?.data}');
  }
}
```

## CORS

Browser apps work from any origin by default. The server owner can limit it with the environment variable
`AQUAVIZ_CORS_ORIGINS`, for example `https://app.example.com,http://localhost:5000`.
