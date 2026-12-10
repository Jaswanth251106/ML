# Official GEC Assessment Labels

**Status:** M6 is **NOT STARTED**. This folder contains no code yet.

## Purpose
Collect the official groundwater categories (**Safe, Semi-Critical, Critical,
Over-Exploited**) for each assessment unit, from the official Dynamic Ground Water Resource
Assessment (GEC methodology). These are the **only** permitted training labels for Model 3.

## Assessment units differ by state
States assess at different unit levels, for example:
- Block.
- Mandal.
- Taluk.
- Firka.
- Watershed.
- Valley.

Unit boundaries and names can change between assessment years. Each label record keeps the
state's own unit type and name exactly as published.

## Assessment year and provenance
Each label record carries:
- Assessment year (for example, the 2025 assessment based on 2024-25 data).
- State.
- Unit type.
- Unit name and code (if any).
- Category.
- Source document title and issuing authority.
- URL or file checksum.
- Page or table reference.

Units listed as "Saline" (poor quality) are a separate, non-quantity category. They are
recorded but not mapped into the four classes without an explicit decision.

## Leakage rule
Stage-of-extraction percentages, recharge and extraction volumes **define** the category.
They may be stored for validation, but must not be used as predictor features in the
environmental-input classifier.

## Layout
- `src/`: label extraction and validation code (M6).
- `tests/`: offline tests (M6).
- Raw output: `data/raw/gec_labels/`.
