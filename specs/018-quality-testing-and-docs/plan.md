# Implementation Plan: Quality, testing and docs

**Feature ID**: 018 · **Original IDs**: Constitution XI · **Status**: 6 of 9 tasks checked, 3 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Shared architecture, technical context, constitution check, decisions and risks are in the [foundation plan](../000-platform-foundation/plan.md).

### 13. Testing and validation strategy

| Layer | Tool | What it proves |
| ----- | ---- | -------------- |
| Workflow lint | `scripts/check_workflows.py` | Constitution I/III rules: node count, Code node size and no network, Error Workflow set, description present, naming prefix, no secret-like values |
| Secrets | `gitleaks` pre-commit | No keys or tokens committed |
| Database | pytest + psycopg on an empty database | Migrations apply; constraints reject bad data (missing channel, duplicate production key, cross-channel asset); `budget_reserve` blocks over-cap requests and counts retries |
| Renderer | pytest | Contract matches [renderer-api.yaml](../010-rendering-and-quality/contracts/renderer-api.yaml); render output dimensions, duration, audio; caption files and timing; thumbnail size |
| Workflow end-to-end | pytest driver + `test-*` workflows in the test stack, mock providers | One Short and one long-form to `ready_for_review`; budget breach; duplicate plan and duplicate upload; approval gate (no publish without approval, void after change); wrong-channel adapter refused; resume after killing n8n mid-stage; quality failure path |
| Integrations | `test-int-*` workflows | One success and one failure path per `int-*` and `cap-*` (mock and, opt-in, real provider with a tiny request) |
| Web application | Vitest (unit: auth, validation, path checks) in the `web` image's test stage; pytest HTTP tests against the test stack's `web` service | Every page and API refuses unauthenticated and cross-origin requests; decisions reach `ui-review-decision` and produce the same rows as the n8n path; outdated hashes refused; preview path checks; no secret strings in `.next/static` |
| Acceptance | [quickstart.md](../000-platform-foundation/quickstart.md) | Manual end-to-end with real providers on one test channel, kept private |

A workflow change is imported into the production instance only after its lint and tests pass
(constitution XI). Real-provider tests go through the same budget checks.
