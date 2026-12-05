# Channel onboarding

How to connect Google Drive and a YouTube channel to the stack, and how to re-authorize them later
(spec FR-203–FR-207, FR-1201). Do the "One-time setup" once per installation, then "Add a channel"
for every channel.

> **What is tested.** Every workflow in this runbook is tested automatically against mock Drive and
> mock YouTube (`scripts/run-tests.sh`). The live Google sign-in, Drive and YouTube calls have
> **not** been run yet: they need your own Google account. Follow "Verifying live access" below the
> first time and record the result in the table at the end.

This guide never contains real channel IDs, client IDs or secrets. Values you enter come from your
own Google account and live only in the n8n credential store (encrypted with `N8N_ENCRYPTION_KEY`).

## One-time setup

### 1. Google Cloud project and OAuth client

1. Open <https://console.cloud.google.com/> with the Google account that will own the automation
   (it needs access to Google Drive and to every YouTube channel you will connect).
2. Create a project, for example `ytauto`.
3. **APIs & Services → Library**: enable **YouTube Data API v3** and **Google Drive API**.
4. **Google Auth Platform → Branding** (older consoles: *OAuth consent screen*): user type
   **External**, app name of your choice, your email as support and developer contact.
5. **Audience**: press **Publish app** so the status is **In production**. Do not submit the app for
   verification (clarification 2026-12-02 Q5). An unverified app in production shows an
   "unverified app" warning at every sign-in, which you accept; its authorizations do not expire
   after seven days the way "Testing" ones do.
6. **Data Access**: add the scopes
   `https://www.googleapis.com/auth/drive.file`,
   `https://www.googleapis.com/auth/youtube.upload`,
   `https://www.googleapis.com/auth/youtube.force-ssl`.
7. **Clients → Create client**: type **Web application**. Authorized redirect URI:
   `http://localhost:5678/rest/oauth2-credential/callback` (the n8n editor shows the same URL in
   every OAuth credential as "OAuth Redirect URL"). Keep the client ID and secret in your password
   manager; you will paste them into n8n credentials only.

### 2. YouTube quota numbers

**IAM & Admin → Quotas** (filter "YouTube Data API v3"): note the daily limit (usually 10,000 units)
and check the per-method costs in the YouTube Data API documentation for `videos.insert`,
`videos.update`, `captions.insert`, `thumbnails.set`, `channels.list` and `videos.list`. The defaults
in `provider_quotas` are placeholders marked `confirmed = false`. Correct and confirm them:

```bash
docker compose exec -T postgres psql -U ytauto -d ytauto -c "SELECT bucket, method, unit_cost, daily_limit, confirmed FROM provider_quotas ORDER BY method"
```

```bash
docker compose exec -T postgres psql -U ytauto -d ytauto -c "UPDATE provider_quotas SET unit_cost = 1600, confirmed = true WHERE provider = 'youtube' AND method = 'videos.insert'"
```

Repeat the `UPDATE` per method with the numbers you found (and `daily_limit` if yours differs).
`int-youtube` refuses a call that would exceed the limit (`quota_exhausted`) and the call is retried
after the quota resets at midnight Pacific time.

### 3. Google Drive credential (`drive-main`)

`scripts/setup-credentials.sh` created an empty credential named **drive-main** (installation guide
step 6).

1. n8n editor → **Overview → Credentials → drive-main**.
2. Paste the client ID and secret. Leave the scope as `https://www.googleapis.com/auth/drive.file`.
3. **Sign in with Google**, choose the automation account, accept the unverified-app warning, allow
   access. The credential shows "Account connected".

`drive.file` lets the stack see only files and folders **it created**. The `YouTube-Automation`
folder tree is created by the stack; anything you add to it by hand in the Drive web interface is
invisible to the stack and is never read or archived. Do not move or rename the stack's folders:
their IDs are cached in `drive_folders`.

### 4. Settings the stack needs before planning

```bash
docker compose exec -T postgres psql -U ytauto -d ytauto -c "UPDATE settings SET value = '\"Europe/London\"' WHERE key = 'timezone'"
```

Do the same for `operator_name` (the name recorded on approvals) and `notify_email` (where failure
and review notifications go). Use your own values; strings are JSON, hence the inner double quotes.

## Add a channel

Prerequisites: the channel exists on YouTube (create it by hand at <https://www.youtube.com/>), and
its niche is **approved** in the web application (niches arrive in Milestone 3).

### 1. Adapter workflow and credential

```bash
scripts/new-channel-adapter.sh cooking-science
```

Use the slug you will give the channel (lowercase letters, digits, dashes). The script:

- creates an empty YouTube credential **youtube-cooking-science** limited to the scopes
  `youtube.upload` and `youtube.force-ssl`;
- writes `workflows/int/int-youtube-adapter--cooking-science.json` from the template and imports
  and publishes it;
- prints `adapter_workflow_id=...`. Keep that value for the form.

An adapter created before Milestone 6 lacks the captions and thumbnail uploads: create it again
from the current template (delete the old file and workflow first) and keep the same credential.

(The plan describes duplicating the template by hand in the editor; the script does the same thing
reproducibly and binds the copy to exactly one credential.)

### 2. Sign the credential in to the right channel

1. n8n editor → **Credentials → youtube-cooking-science**: paste the client ID and secret.
2. **Sign in with Google**. On Google's account chooser pick the **brand account / channel** you are
   onboarding (not just the Google account), accept the unverified-app warning, allow access.

If the wrong channel is chosen, verification in step 4 fails with `channel_mismatch` and nothing is
ever uploaded through this adapter: every adapter call first checks that the signed-in channel is
the expected one.

### 3. Register the channel

Open <http://localhost:5678/form/channel-onboarding> (user `operator` and the password of the
**review-basic-auth** credential) and fill in:

| Field | Value |
| ----- | ----- |
| Display name | Shown in Drive as `Channels/<Display-Name>` (letters and digits; other characters become dashes). Must be unique |
| Channel slug | The slug used in step 1 |
| YouTube channel ID | `UC...` from YouTube Studio → Settings → Channel → Advanced settings |
| Language, voice | Channel language (e.g. `en`) and the TTS voice ID (Milestone 4) |
| Made for kids, allowed formats, allocation weight, daily budget | Channel production settings |
| Adapter workflow ID | Printed in step 1 |
| Brand logo, brand font | Optional; PNG or JPEG logo, TTF or OTF font; stored in Drive `Brand/` and used in thumbnails and renders |

The second page lists only approved niches that have no channel yet. Submitting creates the channel
in status **onboarding**, creates `Channels/<Name>/{Brand,Content-Calendar,Daily-Production}` in
Drive, stores the brand files, and records a **niche-to-channel link** waiting for approval.

### 4. Approve and verify

1. Approve the niche-to-channel link in the web application (<http://localhost:3000>, Niches
   page: task T121, Milestone 3; until then the approval is recorded with SQL as in
   `tests/e2e/conftest.py::approve_link`).
2. Verify the channel: in the web application open **Channels**, the channel, and press **Verify**.
   The n8n form stays as the fallback: open <http://localhost:5678/form/channel-verify>, enter the
   slug. Both run `ops-auth-health` for the channel: the Drive credential must work and
   `channels.list?mine=true` must return the stored channel ID. The channel becomes **active** only
   when both pass and the link is approved.

The button (or the form's result page) shows the status. Possible outcomes:

| Shown | Meaning | What to do |
| ----- | ------- | ---------- |
| `active` | Ready for production | — |
| `onboarding`, YouTube ok | Link not approved yet, or Drive check failed | Approve the link; check `drive-main` |
| `onboarding`, `channel_mismatch` | Credential signed in to another channel | Redo step 2 choosing the right channel, verify again |
| `onboarding`, `auth_failed` | Credential not signed in or revoked | Redo step 2 |

## Re-authorization

`ops-auth-health` also runs for every channel (schedule added in Milestone 7). A channel whose
authorization fails becomes **auth_failed**, receives no new videos, and you get an email
"Authorization check failed" listing the channels and errors.

1. n8n editor → the channel's credential (`youtube-<slug>`) or `drive-main` → **Reconnect** / sign in
   again with the same Google account and channel.
2. Press **Verify** on the channel's page (or use the `channel-verify` form) again. On success the
   channel returns to **active**.

To stop a channel from getting new videos, press **Pause** on its page; **Resume** returns it to
**active** once its authorization is verified (FR-208). Verification never resumes a paused channel.

Typical causes: the Google password changed, access was removed at
<https://myaccount.google.com/permissions>, or the OAuth app was set back to "Testing" (whose
authorizations expire after seven days).

## Verifying live access

Do this once after the one-time setup with a test channel, then fill in the record below.

1. `scripts/new-channel-adapter.sh <test-slug>`, sign the credential in (steps 1–2).
2. Register the channel, approve the link, verify (steps 3–4). Expected: status `active`, and in
   Drive a `YouTube-Automation/Channels/<Name>/` tree with three subfolders.
3. Verify with a credential signed in to a **different** channel. Expected: `channel_mismatch`,
   status not active.

Until this record has a passing row, treat live Drive and YouTube access as **unverified**.

4. Publishing (Milestone 6): approve one finished test video with **keep private**. Expected: a
   private video on the test channel with title, description, tags, captions, thumbnail and the
   synthetic-content setting; its URL on the video page; no second upload on later ticks. Then check
   one **publish at a time** approval and confirm the scheduled time in YouTube Studio.
5. In Google Cloud Console, confirm the quota costs of `videos.insert`, `captions.insert`,
   `thumbnails.set` and `videos.update` and set them with `confirmed` in `provider_quotas`.

| Date | Check | Result |
| ---- | ----- | ------ |
| — | Live Drive folders, live channel check, mismatch refusal | not run yet |
| — | Live private upload, captions, thumbnail, processing status, privacy change, scheduling | not run yet |
