# Workflow conventions

Rules every n8n workflow in `workflows/` follows (constitution I–III, XI). `scripts/check_workflows.py`
enforces the mechanical ones; the rest are checked in review.

## Names, layers, IDs

| Prefix | Folder | Purpose | Called by |
| ------ | ------ | ------- | --------- |
| `main-` | `workflows/main/` | Orchestration (tick, daily plan) | Schedule |
| `stage-` | `workflows/stage/` | One production stage | `main-advance-video` |
| `cap-` | `workflows/cap/` | One AI capability, provider-neutral | stages |
| `int-` | `workflows/int/` | One external system or shared service | any |
| `ui-` | `workflows/ui/` | Forms and webhooks for the Operator | browser |
| `ops-` | `workflows/ops/` | Health, errors, housekeeping | schedule / other workflows |
| `test-` | `workflows/test/` | Test stack only; never imported into production | tests |

- Every workflow has a **description** saying what it does, its input, and the spec requirements it
  implements.
- Workflow IDs are fixed 16-character strings (for example `IntDriveFile0001`) so that Execute
  Workflow nodes reference them by ID and imports keep them stable. A channel adapter's ID is
  derived from its slug by `scripts/new-channel-adapter.sh`.
- Sub-workflows are called with **Execute Workflow** (source database, by ID, wait for completion).
  n8n 3.x runs only **published** sub-workflows; `scripts/import-workflows.sh` publishes everything
  it imports.
- At most 40 nodes per workflow; Code nodes at most 100 lines, no network calls, no environment
  access, no FFmpeg (rendering runs in the renderer service).

## Credentials

Workflows reference credentials by ID and name only; secrets never appear in workflow JSON.

| Credential | Type | Created by |
| ---------- | ---- | ---------- |
| `ytauto-db` (`YtautoDbCred0001`) | Postgres, application role | `scripts/setup-credentials.sh` (from `.env`) |
| `drive-main` (`DriveMainCred001`) | Google Drive OAuth2, scope `drive.file` | placeholder by the script; Operator signs in |
| `notify-smtp` (`NotifySmtpCred01`) | SMTP | placeholder by the script; Operator fills in |
| `web-api-auth` (`WebApiAuthCred01`) | Header Auth, header `X-Ytauto-Key`; every `ui-` webhook the web application calls | `scripts/setup-credentials.sh` (from `WEB_N8N_API_KEY` in `.env`, rewritten on every run) |
| `review-basic-auth` (`ReviewBasicAuth1`) | Basic Auth for forms and the review page | the script (random password; Operator changes it) |
| `youtube-<slug>` | YouTube OAuth2, scopes `youtube.upload` + `youtube.force-ssl` | `scripts/new-channel-adapter.sh`; Operator signs in |

## Error handling

- `main-`, `stage-`, `ops-` and `ui-` workflows set **Error Workflow = `ops-error-handler`**. It marks
  the failed execution's open stage runs `failed` (retryable), releases video leases it held, logs a
  `stage_failed` (or `workflow_failed`) event and notifies.
- Nodes that can fail for expected reasons (database constraints, HTTP calls, file reads) use
  **On Error → Continue (using error output)** and route the error output to a node that returns
  the **normalized error object**:

  ```json
  {"retryable": false, "code": "invalid_path", "message": "...", "provider": "google_drive", "http_status": null}
  ```

  HTTP mapping: 429 and rate-limit reasons → `provider_rate_limited` (retryable); 5xx and network
  errors → `<service>_unavailable` (retryable); 401/403 → `auth_failed`; 404 → `not_found`; other →
  `provider_error`. Database errors raised by the schema carry a stable code as their message
  (`budget_exceeded_video`, `channel_mismatch`, `invalid_video_transition`, ...).
- `int-` workflows return `{ok, ..., error}`; `stage-` workflows return the stage contract
  `{outcome, error, assets, outputs}` ([contracts/stage-workflow.schema.json](../specs/001-youtube-automation-pipeline/contracts/stage-workflow.schema.json)).

## Templates

`workflows/templates/` holds starting points that are never imported:

- `stage.template.json`: validates the stage input contract (returns `invalid_input`), a "Stage
  work" placeholder, success output, normalized error output. Copy it, rename to `stage-<name>`,
  replace "Stage work".
- `int.template.json`: input check, one HTTP call with the error mapping above.
- `int-youtube-adapter.template.json`: the per-channel YouTube adapter; use
  `scripts/new-channel-adapter.sh`, not a manual copy.

## Modes for tests and dry runs

`settings.integration_modes` switches external systems without changing workflows:
`drive` = `live` | `mock` (deterministic IDs, copies under `/work/_mock_drive/`) | `mock_unavailable`
(simulated outage); `youtube` = `live` | `mock` (calls `int-youtube-adapter--mock`; the mock's
authenticated channel can be overridden with `settings.mock_youtube`); `notify` = `email` |
`record_only`. The test stack sets all three to mock (`db/seeds/test/01-mock-mode.sql`).

## Files under /work

n8n's file node cannot create folders. Workflows ask the renderer (`POST http://renderer:8080/workdirs`)
to create a folder before writing into it. Paths are always absolute under `/work`, with segments
of `[A-Za-z0-9._-]` and no `.`/`..`.

## Testing workflows

The test stack imports `workflows/test/`. `test-harness` (POST `/webhook/test-harness`
`{workflow_id, input | items}`) runs any workflow by ID and returns its output items; pytest tests in
`tests/e2e/` drive workflows through it and assert on database rows. Each `int-` and `ops-` workflow
has success and failure tests there (constitution XI).

## Changing a workflow

1. Edit in the n8n editor of the test stack or production.
2. `scripts/export-workflows.sh` (or `--test`) writes normalized JSON into `workflows/<layer>/`.
3. `scripts/check_workflows.py workflows` and `scripts/run-tests.sh`, then commit.
