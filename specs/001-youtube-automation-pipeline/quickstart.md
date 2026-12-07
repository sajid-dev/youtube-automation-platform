# Quickstart: Validating the YouTube Automation System

**Feature**: `001-youtube-automation-pipeline` | **Plan**: [plan.md](plan.md)

This guide proves the system works end to end. It references files that the implementation phase
creates (Compose file, scripts, runbooks); it is a validation guide, not an installation manual —
the full installation steps live in `docs/runbooks/installation.md`.

## Prerequisites

- macOS with Docker Desktop, at least 4 CPUs and 8 GB RAM assigned (6 CPUs / 10 GB recommended).
- Python 3.12 on the host (for tests and lint), `gitleaks` installed.
- For real-provider scenarios only (V8 onwards): the Operator's own accounts and keys for
  Anthropic, fal.ai, ElevenLabs, a Google Cloud project with the YouTube Data API v3 and Drive API
  enabled, one **test** YouTube channel, and an SMTP account. Nothing in this repository supplies
  or assumes these values.

## Setup (once)

```bash
cp .env.example .env
```

Edit `.env`: set `N8N_ENCRYPTION_KEY` (long random value, also saved in a password manager),
and database passwords. The time zone is not set here: after the first start set `timezone` on the
web Settings page (General); everything follows it.

```bash
docker compose up -d
```

```bash
docker compose ps
```

Expected: `postgres`, `n8n`, `renderer`, `backup` are `healthy`; `migrate` exited with code 0.

```bash
./scripts/import-workflows.sh
```

Expected: every workflow under `workflows/` (except `workflows/test/`) imported with its stable ID.

Web application (after the web milestone, tasks T111–T118):

```bash
scripts/set-web-password.sh
```

Open <http://localhost:3000>, sign in. Expected: the overview page loads; `docker compose ps` shows
`web` healthy with port `127.0.0.1:3000`; opening <http://localhost:3000/api/actions> with a GET
or without signing in is refused.

## Automated checks (no external accounts, zero cost)

```bash
./scripts/run-tests.sh
```

This runs, in order: workflow lint, gitleaks, database migration and constraint tests, renderer
tests, then starts the test stack (`ytauto-test`, port 5679, mock providers) and runs the
end-to-end `test-*` workflows. Expected: all pass. Scenarios covered:

| # | Scenario | Expected outcome |
| - | -------- | ---------------- |
| V1 | Daily plan with two mock channels | Exactly 3 videos planned (2 Shorts, 1 long-form) in total; running the plan again adds nothing |
| V1b | On-demand Short before the daily plan, then the plan, then another on-demand Short | Plan adds 1 Short + 1 long-form; the day stays at 3; the extra request is refused |
| V2 | Produce one Short and one long-form with mock providers | Both reach `ready_for_review`; every file listed in spec FR-1101 recorded in `assets` with a Drive ID (mock Drive folder in test stack); quality reports pass |
| V3 | Daily cap set to $0.01 with mock prices > 0 | First paid step refused; video `budget_blocked`; event and notification recorded; no further cost entries |
| V4 | Kill n8n during `images`, restart | Video resumes at `images`; no duplicate cost entries for completed stages |
| V5 | Approve, then change `metadata.json` | Approval voided; `stage-publish` refuses; video returns to review |
| V6 | Adapter returns a different channel ID | Upload refused with `channel_mismatch`; nothing uploaded |
| V7 | Upload retried after a simulated crash with intent recorded | Existing upload adopted; exactly one publication |
| V7b | Renderer produces a 70-second Short (fixture) | `quality_failed` after one auto-fix attempt; not sent for review |

## Manual validation with real providers (one test channel, stays private)

**V8 – Configure**: enter provider pricing rows following `docs/runbooks/provider-pricing.md`
(web application → Settings → Providers); create n8n credentials (Anthropic, fal.ai, ElevenLabs,
Google Drive, YouTube API key, SMTP, review Basic Auth for the onboarding form); set caps to low values for testing (e.g. $2 per Short, $5 daily).
Expected: `ops-auth-health` reports Drive OK.

**V9 – Niche discovery**: sign in to `http://localhost:3000`, press "Run niche discovery" on
the overview. Expected: within about 15 minutes a ranked list appears, each with five scores,
pillars, ≥ 3 example topics, ≥ 3 evidence links; cost recorded under `_global` and within
`niche_discovery_cap_usd`.

**V10 – Onboard the test channel**: approve one niche; complete `ui-channel-onboarding`; create
the channel's YouTube credential and adapter workflow following
`docs/runbooks/channel-onboarding.md`; press "Verify" on the channel's web page. Expected: channel `active`; Drive tree
created; a deliberately wrong adapter is refused.

**V11 – Produce**: before the daily start time, trigger an on-demand Short for the test channel (it
takes one of the day's Short slots, so the daily plan later adds at most one more Short). Expected: notification email
with Drive links and a link to the web review page, which shows the package and plays the preview; total cost ≤ cap; captions in sync when watching
the preview.

**V12 – Publish privately**: approve with "keep private". Expected: video appears on the test
channel as private with title, description, tags, captions, and the synthetic-content setting;
YouTube ID and URL recorded; no second upload when the tick runs again.

**V13 – Backup and restore**: wait for (or trigger) a backup; restore into a fresh test stack with
`scripts/restore.sh`. Expected: same channels, videos, approvals, and costs; credentials usable
because the same `N8N_ENCRYPTION_KEY` was supplied.

## Acceptance before daily use

- V1–V13 pass.
- One full day on mock providers completes within 6 hours of the start time (SC-001 timing check
  on this hardware).
- Restore test (V13) recorded in `docs/runbooks/backup-restore.md` with the date.
