from __future__ import annotations

import hashlib
import json
from datetime import date

from level1_groundwater.src import collector as col
from level1_groundwater.src.checkpoint import Checkpoint

from .fakes import FakeWris, Workspace, no_sleep

TODAY = date(2026, 12, 2)
LEGACY_CODE_VERSION = "level1_groundwater 0.1.0 (M2)"       # the writer of the M2 sample
LEGACY_ARCHIVE_FORMAT = "aquaviz-gw-raw-1"
LEGACY_PARSER = "gw-parser-1"


def rewrite_sidecar(ctx, uid: str, mutate) -> None:
    """Change one archived sidecar and make every recorded checksum agree with the new bytes.

    Only the content is then wrong, so only a provenance check can find it.
    """
    arch = ctx.archive()
    with Checkpoint(ctx.profile.checkpoint_path) as cp, cp.tx() as c:
        rel = c.execute("SELECT meta_rel FROM attempts WHERE attempt_uid=?", (uid,)).fetchone()[0]
        side = json.loads(arch.resolve(rel).read_bytes().decode("utf-8"))
        mutate(side)
        mb = (json.dumps(side, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8")
        arch.resolve(rel).write_bytes(mb)
        sha = hashlib.sha256(mb).hexdigest()
        c.execute("UPDATE attempts SET meta_sha256=? WHERE attempt_uid=?", (sha, uid))
        c.execute("UPDATE pages SET meta_sha256=? WHERE attempt_uid=?", (sha, uid))


def make_legacy(ctx, wid: str) -> None:
    """Turn one window's evidence into exactly the form the 0.1.0 collector wrote (the M2 sample's form).

    Revision 5 (ADR-0007): relabelling ``runs.code_version`` alone no longer makes evidence
    "historical". Every marker a 0.1.0 writer leaves is changed consistently:
    - sidecar ``archive_format`` and ``collector_version`` (and no ``received_utc``);
    - ledger ``parser_version``;
    - every run's ``code_version``;
    - a receipt without a confirmation list.
    The genuine sample itself is tested in ``test_r_provenance_and_constraints.GenuineSampleTests``.
    """
    with Checkpoint(ctx.profile.checkpoint_path, readonly=True) as cp:
        uids = [r[0] for r in cp.con.execute("SELECT attempt_uid FROM attempts WHERE window_id=?", (wid,))]

    def legacy(side):
        side["archive_format"] = LEGACY_ARCHIVE_FORMAT
        side["collector_version"] = LEGACY_CODE_VERSION
        side.pop("received_utc", None)
    for uid in uids:
        rewrite_sidecar(ctx, uid, legacy)
    with Checkpoint(ctx.profile.checkpoint_path) as cp, cp.tx() as c:
        c.execute("UPDATE attempts SET parser_version=?", (LEGACY_PARSER,))
        c.execute("UPDATE runs SET code_version=?", (LEGACY_CODE_VERSION,))
        c.execute("UPDATE pages SET pagination_meta_json='{}' WHERE window_id=? AND page=0", (wid,))


PAIR ="Tamil Nadu|COIMBATORE|CGWB"
KEY = ("TAMIL NADU", "COIMBATORE", "CGWB")


class CollectorMixin:
    page_size = 10
    budget = 30

    def make(self, data=None, overrides=None, budget=None, clock=None, **fake_kw):
        ov = {"collection": {"page_size": self.page_size, "max_page_size": self.page_size}}
        for k, v in (overrides or {}).items():
            ov.setdefault(k, {}).update(v)
        self.ws = Workspace(self, budget=self.budget if budget is None else budget, overrides=ov)
        self.fake = FakeWris(data=data or {}, **fake_kw)
        self.clock = clock
        self.fake.clock = clock
        self.ctx = self.context("sample")
        return self.ctx

    def context(self, profile: str):
        clock = getattr(self, "clock", None)
        if clock is None:
            return col.Context(self.ws.cfg, self.ws.cfg.profile(profile), transport=self.fake, today=TODAY,
                               sleep=no_sleep, project_config=self.ws.project_cfg)
        return col.Context(self.ws.cfg, self.ws.cfg.profile(profile), transport=self.fake, today=TODAY,
                           sleep=clock.sleep, project_config=self.ws.project_cfg, utc_clock=clock.utcnow,
                           monotonic=clock.monotonic)

    def plan(self, start="2024-01-01", end="2024-01-31", pair=PAIR, ctx=None):
        return col.cmd_plan(ctx or self.ctx, [], [], [], [pair], start, end, True, False)

    def collect(self, max_requests=None, command="sample", ctx=None, limit_windows=None, requeue=False):
        return col.cmd_collect(ctx or self.ctx, command, max_requests, {}, limit_windows, False, False, requeue)

    def cp(self, ctx=None):
        return Checkpoint((ctx or self.ctx).profile.checkpoint_path, readonly=True)

    def windows(self, ctx=None):
        with self.cp(ctx) as cp:
            return [dict(r) for r in cp.con.execute("SELECT * FROM windows ORDER BY start_date, depth")]
