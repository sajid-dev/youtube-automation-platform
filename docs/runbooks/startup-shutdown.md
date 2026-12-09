# Startup, shutdown, and status

All commands run from the repository folder. `scripts/stack.sh` wraps the common ones; the plain
`docker compose` commands next to them do the same thing.

| Task | Command |
| ---- | ------- |
| Start | `scripts/stack.sh start` |
| Status | `scripts/stack.sh status` |
| Stop (data kept) | `scripts/stack.sh stop` |
| Back up now | `scripts/stack.sh backup` |
| Logs | `scripts/stack.sh logs n8n` |
| After `git pull` | `scripts/stack.sh setup` ([installation.md](installation.md) "Updating to a new version") |

`setup` ends by publishing the workflows, which takes a few minutes and prints `published N of M`. Let it
finish: interrupting leaves workflows switched off (run `scripts/import-workflows.sh` to repair).

## Start

```bash
docker compose up -d --wait
```

Waits until every service is healthy (or reports which one is not). The `migrate` service runs any
new database migrations and exits; n8n starts only after it succeeds. Starting does **not** import
changed workflows or create new credentials; after pulling new code use `scripts/stack.sh setup`.

## Status

```bash
docker compose ps -a
```

```bash
curl -s http://127.0.0.1:5678/healthz
```

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3000/api/health
```

`postgres`, `renderer`, `n8n`, `web` and `backup` should be `healthy`; `migrate` should show `Exited (0)`;
n8n answers `{"status":"ok"}` and the web application `200`. `scripts/stack.sh status` shows all of
this plus the newest backup. The web **Operations** page shows the same health from inside the stack.
An unhealthy `backup` means the last backup failed or is too old ([backup-restore.md](backup-restore.md)).

## Logs

```bash
docker compose logs --tail 100 n8n
```

Replace `n8n` with `postgres`, `renderer`, `web`, `backup` or `migrate`. Logs rotate automatically
(5 files × 10 MB per container).

## Stop

For a stop longer than a few minutes (holiday, Docker or macOS update), first press **Pause
production** on the web **Operations** page so no new stage starts, and wait until no render is
running (Monitor page). Stopping in the middle of a stage is safe but repeats that stage: a running
render is failed as `interrupted` and retried, and an upload resumes or is checked against YouTube
before anything is sent again. Press **Resume production** after the next start.

```bash
docker compose stop
```

Stops the containers and keeps all data. Start again with the start command.

```bash
docker compose down
```

Also removes the containers and network; data in the volumes is kept.

**Never** run `docker compose down -v` on the production stack: `-v` deletes the database and n8n
volumes. (The test runner uses `-v` only on the separate `ytauto-test` project.)

## After a Mac restart or Docker Desktop restart

Nothing to do if Docker Desktop starts at sign-in: every service has `restart: unless-stopped`
and returns to healthy on its own (verified by the smoke test, which restarts the stack and
requires all services healthy within 10 minutes). Check with the status commands above. Unfinished
videos resume from their last completed stage on the next production tick (every 2 minutes). If
`daily_plan_enabled` is on and the Mac was off at the daily start time, that day's plan is created when it
comes back the same day.

## Restart one service

```bash
docker compose restart n8n
```

## Apply new migrations

New files in `db/migrations/` are applied on the next start, or immediately with:

```bash
docker compose run --rm migrate
```

Re-running is safe: already applied migrations are skipped.

## Upgrade a pinned image

Image versions are pinned in `docker-compose.yml`; PostgreSQL and pgvector in `db/postgres/Dockerfile`
(base image tag, pgvector tag and commit). To upgrade (for example n8n):

1. Change the tag in `docker-compose.yml` (keep the `backup` service's `postgres` tag on the same
   PostgreSQL version as `db/postgres/Dockerfile`).
2. Run `scripts/run-tests.sh` (uses the test stack; production is untouched).
3. Only if it passes: `scripts/stack.sh setup` (backs up first, then rebuilds and restarts).

A new PostgreSQL **major** version (17 → 18) cannot open the existing data volume. That upgrade is a
restore into a new volume: back up, stop, move the old volume aside (do not delete it), start with
the new image and restore the dumps ([backup-restore.md](backup-restore.md)). Minor versions
(17.12 → 17.13) need nothing special.

## Troubleshooting

| Symptom | Check |
| ------- | ----- |
| `set ... in .env` error on start | `.env` is missing a value; compare with `.env.example` or recreate with `scripts/init-env.sh` (only if no data exists yet) |
| `migrate` exited non-zero | `docker compose logs migrate`; fix the migration, then `docker compose up -d --wait` |
| `n8n` unhealthy | `docker compose logs --tail 200 n8n`; database credentials in `.env` must match the ones used at first start |
| Port 5678 in use | Set `N8N_HOST_PORT` in `.env` to a free port, then `docker compose up -d --wait` |
| A video stays at stage `render` | The render stage polls the renderer job every `render_poll_seconds`. The renderer runs one job at a time, so a long-form render (several minutes) delays the next one. Job state and log: `docker compose exec renderer sh -c 'ls -t /work/jobs \| head'`, then `docker compose exec renderer tail /work/jobs/<job id>.log`. A job running when the renderer restarted is failed as `interrupted` and the stage retries it; unchanged scenes are reused from the segment cache |
| A video ends in `quality_failed` | Open its `quality_report.json` (Drive folder or web review page): the failed checks name the reason. A technical failure (size, duration, audio, A/V sync) was already re-rendered once. Fix the cause (for example the script length), then produce the video again |
| `stage-package` fails with `cost_mismatch` | The cost entries of the video do not add up to `videos.spent_usd`. Nothing was stored. Look at the video's `cost_entries` and the `budget_settle` events before retrying |

## Rendering speed (reference)

Measured on the development Mac with Docker Desktop at 3 CPUs, mock media, preset `medium`: a 48-second
Short renders in under a minute and the whole Short pipeline takes about 1 minute 45 seconds; a
345-second long-form video takes about 4–5 minutes to render (about 40–55 frames per second at 1080p,
limited by encoding). The `render_quality` setting (`crf`, `preset`) trades size and quality against time.

## Publishing

| Symptom | Check |
| ------- | ----- |
| An approved video does not upload | The tick picks it up within 2 minutes. On the video page, look at the `upload` stage run. `channel_mismatch`: the adapter's sign-in is for another channel; nothing was uploaded. `approval_invalid`: the video or metadata changed after approval |
| Upload waits for `youtube_quota` | The day's YouTube quota is used up; the stage continues after the reset at midnight Pacific time |
| `publish` keeps waiting | YouTube is still processing the upload; it is asked again every `publish_poll_seconds` |
| `upload_unverified` | An earlier upload with the same title has no duration yet, so the file is not sent again. It resolves once YouTube reports the duration; check YouTube Studio if the video ends `failed` |
| Publication `failed` with `approval_invalid` | The re-check before changing privacy refused; the video is still private on YouTube |

## More runbooks

[failure-recovery.md](failure-recovery.md) · [backup-restore.md](backup-restore.md) ·
[credential-rotation.md](credential-rotation.md) · [provider-pricing.md](provider-pricing.md)

## Upgrading to the pgvector database image (2026-12-06)

`scripts/stack.sh setup` does this. By hand: the `postgres` service is now built from `db/postgres/`
(the same official image plus pgvector). On an installation created before that, enable the extension
once, then start everything:

```bash
docker compose up -d --build --wait postgres
```

```bash
scripts/setup-extensions.sh
```

```bash
docker compose up -d --build --wait
```

If `migrate` stops with `pgvector_missing`, the second step was skipped.
