# Rainfall early window split

Date: 2026-12-05. Implementation session, REVIEW PENDING. Applied live at the user's request. Rate unchanged (0.5/s).

**Problem.** 1,954 of 1,985 splits came from India-WRIS pagination repeating earlier rows (31 from the 20-page limit).
Requests spent on a split window are discarded: 7,848 of 12,923 data requests. In the checkpoint, windows needing one
page never failed; those needing two or more failed 45-100% of the time.

**Change** (`level2_rainfall/src/rainfall_collector.py`: `_predicted_rows`, `_presplit`). An untouched window predicted
to exceed one page (from the unit's three latest earlier finished windows) is split without a request. Same split
mechanism and request parameters; only date-range sizes differ. Original: `data/interim/gw_speed/original_rainfall/`.

**Measured** (different station groups and short samples, so indicative only):

| Run | Requests | Discarded share | Kept rows/request | Kept rows/hour |
|---|---:|---:|---:|---:|
| 7 (before) | 839 | 65% | 265 | 377,000 |
| 8 (before) | 73 | 60% | 383 | 685,000 |
| 9 (before) | 368 | 47% | 502 | 763,000 |
| 10 (after, first 414) | 414 | 8% | 533 | 932,000 |

**Tests.** 21 run, 20 pass. `test_cli_refuses_without_approval_and_sends_nothing` fails with and without the change
(it expects the real queue to be unapproved).
