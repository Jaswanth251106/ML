"""Train-only preprocessing: statistics are learned from the training rows and applied unchanged to any other rows."""
from __future__ import annotations

import statistics


class MedianStandardizer:
    def fit(self, rows: list[dict], cols: list[str]):
        self.cols, self.med, self.sd = list(cols), {}, {}
        for c in cols:
            v = [float(r[c]) for r in rows if r.get(c) not in (None, "")]
            self.med[c] = statistics.median(v) if v else 0.0
            self.sd[c] = statistics.pstdev(v) if len(v) > 1 and statistics.pstdev(v) > 0 else 1.0
        return self

    def transform(self, rows: list[dict]) -> list[dict]:
        out = []
        for r in rows:
            x = {}
            for c in self.cols:
                miss = r.get(c) in (None, "")
                x[c] = (self.med[c] if miss else float(r[c]) - 0.0)
                x[c] = (x[c] - self.med[c]) / self.sd[c]
                x[c + "__missing"] = 1.0 if miss else 0.0
            out.append(x)
        return out
