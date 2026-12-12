# Test suite audit (2026-12-12)

No test was changed.

## What there is

| Suite | Tests | Needs | Kind | Measured |
| --- | --- | --- | --- | --- |
| `web/tests` | 170 run (Vitest) | nothing | unit, static render | 3.1 s |
| `tests/lint` | 82 run | nothing | static | 5 s |
| `renderer/tests` | 60 functions | renderer image | unit, FFmpeg | not measured |
| `tests/db` | 202 functions | test stack | SQL functions | not measured |
| `tests/smoke` | 17 functions | test stack | health, restore | not measured |
| `tests/e2e` | 171 functions | test stack | n8n pipelines | not measured |
| `tests/web` | 144 functions | test stack | HTTP against the running web app | not measured |

## Findings that change section 15's premise

- There are **no browser tests**. No Playwright, Selenium or similar. `tests/e2e` drives n8n workflows against
  PostgreSQL and the renderer; `tests/web` sends HTTP requests. React Testing Library cannot replace either.
- The web unit tests already use **Vitest**. Adding Jest would be a second test runner for the same job.
- There is **no CI**. `scripts/run-tests.sh` is the single entry point, with a `--no-stack` option.

## Keep on the test stack

- `tests/e2e`, `tests/db`, `tests/smoke`: all of them. They check real workflows, SQL and containers.
- `tests/web`: sign-in and sessions, permissions, every write that must reach n8n and leave an event, numbers that
  must equal SQL, asset serving, read-only role, outage handling.

## Candidates to move to Vitest

Each needs a case-by-case check that the stack test adds nothing, for example that n8n was never called.

| Stack test | Why it may move |
| --- | --- |
| `test_api`: invalid and non-JSON bodies refused before n8n | route validation |
| `test_admin`: bulk limits before n8n, unusable date range | request and period validation |
| `test_niches`: channel workflow actions checked before n8n | request validation |
| `test_settings`: secret fields refused | request validation |
| `test_auth`: foreign or missing origin, throttling | pure server logic |

This is about 10 of 144 tests. The expected saving is seconds, not minutes.

## Where time is more likely to be

Not measured. `run-tests.sh` already prints the time of each step and the 25 slowest tests, so one full run gives the
baseline. Then look at, in this order:

1. Image builds and stack start-up.
2. Fixed `time.sleep` waits (10 places in `tests/e2e`, `tests/web`, `tests/smoke`), some up to 5 s.
3. Running the suites that need no stack first and separately (section 15.6 asks for a command per category).
4. Parallel runs: only `tests/db` looks like a candidate; `tests/e2e` and `tests/web` share one stack.

## Gap

Client-side interaction (filter form, decision buttons, dialogs) has no test. That is the one place React Testing
Library with `jsdom` would add something, under Vitest.

## Expected improvement

Not estimable until the baseline run.
