# Backup and restore

## What is backed up

The `backup` service writes `pg_dump -Fc` files of both databases into `./backups` on this Mac
every day at `BACKUP_TIME` (default 02:00, in your `timezone` setting) and keeps the newest `BACKUP_KEEP`
(14) of each: `ytauto-<stamp>.dump` (channels, videos, approvals, costs, events, settings) and
`n8n-<stamp>.dump` (workflows and encrypted credentials). It catches up after the Mac slept. The
service turns **unhealthy** after a failed backup or when the newest dump is older than 26 hours, and
the failure appears as a `backup_failed` event.

Not in the dumps: generated files (Google Drive is their record) and the working copies in `/work`.

**Also keep, outside this Mac:** `.env` and above all `N8N_ENCRYPTION_KEY`. Without that key the
restored credentials cannot be read. Copy `./backups` somewhere else regularly (Time Machine or
another disk); it protects against losing Docker's volumes, not against losing the Mac.

Take a backup now:

```bash
scripts/stack.sh backup
```

(the same as `docker compose exec -T backup sh /usr/local/bin/backup-loop.sh --once`; the web
**Operations** page has a **Back up now** button that the backup service picks up within a minute).
`scripts/stack.sh setup` also takes one before every update.

## Check that a backup restores (safe)

Restores into scratch databases next to the real ones, prints row counts, and removes them:

```bash
scripts/restore.sh backups/ytauto-<stamp>.dump backups/n8n-<stamp>.dump --verify
```

Do this once before first production use, and again after any migration that changes existing
tables.

## Restore

1. On a new Mac: clone the repository at the commit you were running (or newer), put the saved
   `.env` back (same `N8N_ENCRYPTION_KEY`; it also holds the web sign-in hash), and build the images
   (`docker compose build`).
2. Start once so the databases and roles exist: `docker compose up -d --wait`.
3. Restore. This **replaces** both databases; add `--force` if the application database already
   holds videos:

   ```bash
   scripts/restore.sh backups/ytauto-<stamp>.dump backups/n8n-<stamp>.dump --yes
   ```

   The script stops web, n8n and backup, restores, creates the pgvector extension (a dump from before
   2026-12-06 has none), re-creates the web application's read-only role, starts everything and
   applies newer migrations.
4. The workflows and credentials are the ones in the n8n dump. If the repository is newer than the
   dump, bring them up to date (this re-imports `workflows/` and adds missing credential placeholders):

   ```bash
   scripts/stack.sh setup --no-backup
   ```
5. Sign in to n8n and open one credential; sign in to the web application; compare channels and
   videos with what you expect. Videos whose working copy is gone are downloaded from Drive when
   needed.

## Restore test record

**Last restore test:** none yet.

| Date | Dump | Kind (verify / full) | Result |
| ---- | ---- | -------------------- | ------ |
| — | — | — | not run |
