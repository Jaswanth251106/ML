"""Leakage-safe splits: grouped spatial folds and temporal holdout. Groups never straddle train and test."""
from __future__ import annotations

import random


def grouped_folds(rows: list[dict], group_key: str, k: int = 5, seed: int = 20261206) -> list[list[int]]:
    """Row indices per fold; all rows of a group (district or unit) fall in exactly one fold. Balanced by row count."""
    groups: dict = {}
    for i, r in enumerate(rows):
        groups.setdefault(r[group_key], []).append(i)
    order = sorted(groups, key=lambda g: (-len(groups[g]), str(g)))
    random.Random(seed).shuffle(order)
    order.sort(key=lambda g: -len(groups[g]))
    folds: list[list[int]] = [[] for _ in range(k)]
    for g in order:
        min(folds, key=len).extend(groups[g])
    return folds


def temporal_holdout(rows: list[dict], year_key: str, test_from_year: int) -> tuple[list[int], list[int]]:
    train = [i for i, r in enumerate(rows) if int(r[year_key]) < test_from_year]
    test = [i for i, r in enumerate(rows) if int(r[year_key]) >= test_from_year]
    return train, test


def check_no_group_overlap(rows: list[dict], train: list[int], test: list[int], group_key: str) -> list:
    return sorted(set(rows[i][group_key] for i in train) & set(rows[i][group_key] for i in test))


def check_class_support(rows: list[dict], idx: list[int], label_key: str, classes, minimum: int) -> dict:
    from collections import Counter
    c = Counter(rows[i][label_key] for i in idx)
    return {k: c.get(k, 0) for k in classes if c.get(k, 0) < minimum}
