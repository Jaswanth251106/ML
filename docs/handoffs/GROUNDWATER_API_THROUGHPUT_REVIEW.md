# Groundwater API Throughput Review

Date: 2026-12-05. Implementation session. **No rate was changed and no test request was sent.**

## Official rate-limit evidence
- No official India-WRIS rate limit, quota, concurrency rule or retry guidance was found. Two web searches (2026-12-05)
  returned portal descriptions and data-dissemination policies, none stating an API limit. The Swagger page and any
  terms page on the portal were **not** opened, so this is "not found", not "does not exist".
- `config/collection_parallel.json` already records: no India-WRIS document in this project states a permitted rate.
- Response headers of 13,773 archived responses: `date, server, strict-transport-security, content-type,
  access-control-allow-origin, x-content-type-options, x-xss-protection, connection: close, transfer-encoding`.
  No rate-limit header and no `Retry-After`. No 429 in the ledger (13,773 HTTP 200; 35 attempts without a status).
- Whether limits are per IP, key, session or endpoint: UNKNOWN.

Absence of a published limit is not permission for more traffic.

## Existing project limits (unchanged)
| Traffic | Limit |
|---|---|
| Groundwater | 0.5 requests/s |
| Rainfall + ET together | 0.5 requests/s |
| All India-WRIS traffic from this machine | 1.0 requests/s |

## Is the rate the bottleneck?
Not at present. 200 requests took 400-500 s (2.0-2.5 s each, i.e. the 0.5/s pacer), while the report written after them
took 769-961 s (runs 87, 88). See `GROUNDWATER_SPEED_OPTIMIZATION_REPORT.md`. Once that overhead is removed, the pacer
becomes the largest part of a batch, and a higher rate would then matter.

Median response time was 0.42-1.09 s in runs 87-88. A single sequential worker therefore cannot be assumed to reach
1.0/s; 0.75/s looks plausible. This is an inference, not a measurement.

## Candidates (NOT approved)
| Rate | Needs |
|---|---|
| 0.75/s | NWIC confirmation, operator approval, and a revised combined ceiling (rainfall is active: 0.75 + 0.5 = 1.25 > 1.0) |
| 1.0/s | The same, with rainfall paused or the combined ceiling raised to 1.5/s |

No pacing code was added: the rate is already the single config value `network.requests_per_second` in
`config/groundwater.json`. Changing it also affects the reservation in `config/collection_parallel.json` and the
config hash recorded with each run.

## If approval is obtained: benchmark method
One authorization, one worker, normal ledger and caps. 200 requests at 0.5/s, then 200 at 0.75/s, at a similar time of
day. Measure successful requests, windows resolved, latency, timeouts, HTTP errors, circuit openings, retries, memory.
Stop and revert at the first 429 or 503, any circuit opening, timeouts above 2% of requests (recent ledger overall is
about 0.2%), or any source-wide safety violation.

## Request for official clarification (draft, not sent)
> We collect Ground Water Level data from the India-WRIS API for research, sequentially, at no more than 1 request per
> second across all datasets. Please tell us the permitted request rate and any daily or hourly quota, whether the limit
> applies per IP address or endpoint, whether parallel requests are allowed, and the preferred collection hours.

## Recommendation
Keep 0.5/s. Apply the overhead fix first, ask NWIC, then decide.
