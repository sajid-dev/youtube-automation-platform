# Failure recovery

## Find out what happened

1. Web application → Overview: **need attention** counts failed, quality-failed and budget-blocked
   videos. **Monitor** shows running and waiting stages and held leases.
2. Open the video. The **stage timeline** lists every attempt with its error code, message, cost and
   n8n execution; **Events** has the history. n8n execution data is kept 14 days; the database keeps
   the rest.
3. Service logs:

   ```bash
   docker compose logs --tail 200 n8n
   ```

   ```bash
   docker compose logs --tail 200 renderer
   ```

## Retry or abandon

On the video page, **Retry** starts again at the stage that stopped the video with fresh attempts;
**Abandon** gives the video up. Both work on failed, quality-failed and budget-blocked videos.
Completed stages are not repeated and not paid again.

| Failure | What to do before retrying |
| ------- | -------------------------- |
| `pricing_missing` | Add the price ([provider-pricing.md](provider-pricing.md)) |
| `budget_exceeded_*` | Raise the cap (within the maximum) or wait for the next day; with `resume_budget_blocked` true it resumes by itself |
| `provider_not_configured`, `voice_not_configured`, `auth_failed` | Fix the provider row, channel voice or credential ([provider-keys.md](provider-keys.md)) |
| `provider_refused` | The provider rejected the content; retrying usually fails again |
| `quality_failed` | Read `quality_report.json`; retrying renders again from the same content |
| `channel_mismatch` | The channel's YouTube credential belongs to another channel: sign it in again ([channel-onboarding.md](channel-onboarding.md)) |
| `approval_invalid` | The files changed after approval. If nothing was uploaded the video is back in review; otherwise it can only be abandoned. Delete the private upload in YouTube Studio |
| `video_missing`, `processing_failed` | Check the upload in YouTube Studio |

Temporary errors are retried automatically up to `max_attempts` with growing delays.

## Outages

| Outage | Behaviour | Action |
| ------ | --------- | ------ |
| n8n restarted mid-stage | The lease expires and the stage runs again; finished work is kept | none |
| Renderer restarted mid-job | The job fails as `interrupted` and is retried; unchanged scenes are reused | none |
| Google Drive unreachable | The stage fails and is retried; nothing counts as stored until Drive has it | check `drive-main` if it persists |
| Mail server rejects mail | Kept as `notification_undelivered`, listed in the daily summary, sent again hourly | check `notify-smtp` |
| Disk nearly full (below `min_free_disk_gb`) | Nothing new is produced; one notice is sent | free space; production resumes within an hour |
| Mac asleep | The day's production catches up when it wakes | see [installation.md](installation.md) step 8 |
| YouTube quota used up | The upload waits for the reset (midnight Pacific) and a notice is sent | none |

## Channel authorization

`ops-auth-health` runs daily at 05:00. A failing channel becomes `auth_failed` and gets no new
videos; follow "Re-authorization" in [channel-onboarding.md](channel-onboarding.md).

## Last resort

Restore from a backup: [backup-restore.md](backup-restore.md).
