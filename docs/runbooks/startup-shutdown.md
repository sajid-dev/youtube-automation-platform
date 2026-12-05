# Startup, shutdown, and status

All commands run from the repository folder.

## Start

```bash
docker compose up -d --wait
```

Waits until every service is healthy (or reports which one is not). The `migrate` service runs any
new database migrations and exits; n8n starts only after it succeeds.

## Status

```bash
docker compose ps -a
```

```bash
curl -s http://127.0.0.1:5678/healthz
```

`postgres`, `renderer`, and `n8n` should be `healthy`; `migrate` should show `Exited (0)`.

## Logs

```bash
docker compose logs --tail 100 n8n
```

Replace `n8n` with `postgres`, `renderer`, or `migrate`. Logs rotate automatically
(5 files × 10 MB per container).

## Stop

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
videos resume from their last completed stage once the orchestration workflows exist
(Milestone 3 onward).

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

Image versions are pinned in `docker-compose.yml`. To upgrade (for example n8n):

1. Change the tag in `docker-compose.yml`.
2. Run `scripts/run-tests.sh` (uses the test stack; production is untouched).
3. Only if it passes: `docker compose up -d --wait` to upgrade production.

## Troubleshooting

| Symptom | Check |
| ------- | ----- |
| `set ... in .env` error on start | `.env` is missing a value; compare with `.env.example` or recreate with `scripts/init-env.sh` (only if no data exists yet) |
| `migrate` exited non-zero | `docker compose logs migrate`; fix the migration, then `docker compose up -d --wait` |
| `n8n` unhealthy | `docker compose logs --tail 200 n8n`; database credentials in `.env` must match the ones used at first start |
| Port 5678 in use | Set `N8N_HOST_PORT` in `.env` to a free port, then `docker compose up -d --wait` |
