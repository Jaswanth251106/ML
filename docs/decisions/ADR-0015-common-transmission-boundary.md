# ADR-0015 — One transmission boundary for every India-WRIS request; legacy M2 acquisition closed

- **Status:** Proposed by the implementing agent (Claude Code), 2026-12-03. Subject to an independent
  review by a separate Claude Code session (ADR-0013) and the user's authorization. M2 stays
  **REVIEW PENDING**; M3 stays **NOT STARTED**; `m3_gate.M2_GATE_INTEGRATION` stays **False**.
- **Extends:** ADR-0012, ADR-0014. **Responds to:** H1 of
  `docs/milestone_reports/M3_prelive_safety_check_20261203T152035.md`.
- **New dependencies:** none.

## Context
Before this change, the M3 gate protected only the **M3 profiles** (`collection`, or any profile with
`requires_m3_authorization`). M2 profiles were bounded only by `request_budget`, and that value is
read from an editable configuration file.

A configuration with a new `sample` budget and checkpoint therefore let
`collect_groundwater.py discover|sample|start|resume` build the live HTTPS transport and send
requests with no M3 authorization. Reproduced offline: 3 of 3 requests reached the network layer
(`logs/m2m3_authfix_20261203T154155/repro_BEFORE.log`, route 2).

## Decision
1. **The common boundary is the live transport's send function.**
   - `transport.urllib_transport` is the only project code that imports a network library
     (enforced by group Y).
   - Its `send` calls `m3_gate.transmission_problems(authorization, host, path)` **immediately
     before every real-network send**. It also refuses once it has sent `authorization.max_sendable`
     requests.
   - A refusal raises `TransmissionNotAuthorized`, a subclass of `HostNotAllowed`. Callers already
     treat that as "refused before sending; the reservation stays charged".
   - The check requires:
     - `M2_GATE_INTEGRATION is True`;
     - an `m3_gate.GateDecision` that is `allowed`;
     - phase A–D;
     - positive budgets;
     - the run tag of its own phase and authorization;
     - for data phases, window IDs that hash to the authorized scope;
     - the **pinned** host `indiawris.gov.in`;
     - an endpoint path of that phase.

     Host and paths are pinned in `m3_gate.SOURCE_HOSTS` and `m3_gate.ENDPOINT_PATHS`, in code,
     **not read from the configuration**.
   - An in-process stub handler (an `HTTPSHandler` subclass with its own `https_open`) never reaches
     the network and needs no authorization. A real or inherited handler counts as live.
2. **The only live decisions are allowed M3 gate decisions.**
   - `m3_collect.live_transport_factory(cfg, decision)` receives the decision that `m3_gate.evaluate`
     just allowed.
   - `collector._client` builds the live transport only for an M3 profile, and only after
     `m3_decision_problems` passes, with `authorization=ctx.m3_decision`.
3. **New legacy M2 acquisition is disabled.**
   - Without an injected in-process transport, an M2 profile is refused with
     `LEGACY_ACQUISITION_DISABLED`. This happens **before its checkpoint is opened** (nothing is
     written) in `cmd_discover` (when the run would send) and `cmd_collect` (not `--dry-run`), and
     again in `_client`.
   - New sample requests are **not** redirected into an M3 authorization. A future sample
     acquisition would need its own reviewed authorization design.
4. **Offline commands are unchanged** and need no authorization: `status`, `verify`, `audit`,
   `plan`, `--dry-run`. The M2 sample stays verifiable with the same command.
5. **Accounting is unchanged.** The SQLite ledger stays the only budget: reserve before sending,
   every attempt and retry charged, UNCERTAIN after a crash, nothing refunded. The transport's own
   count is an invariant check, not a second budget: it can only be stricter than the ledger, which
   enforces the same `max_sendable` per invocation.

## Consequences
- With the flag False (today), **no** code path can put a request on the wire through the project
  transport, whatever the profile, configuration, checkpoint or subcommand.
- After the reviewed flag change, only `m3_collect.py`, with an ACTIVE, scope-bound authorization,
  can send.
- A refused unauthorized live send inside an M3 run is recorded as a HOST_NOT_ALLOWED attempt, and
  its reservation stays charged (conservative).
- **Residual risks:**
  - Python code written to call `collect_groundwater.main(transport=...)` or the M2 executor with
    its own HTTP client is code authorship, not configuration. Code review covers it.
  - Endpoint *paths* for M3 now come from code. Changing them needs a reviewed code change.
- **Test changes:**
  - The helper of `test_i_failures.TransportClassificationTests` now supplies an allowed test
    decision and patches the flag for that call. Its assertions are unchanged.
  - One source-text assertion in `test_w` now names the new factory call. The ordering it checks
    (the refusal return precedes the factory call) is unchanged.
  - New group Y: `test_y_transmission_boundary.py`.
