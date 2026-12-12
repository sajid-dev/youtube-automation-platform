# Channel onboarding

How to connect Google Drive and a YouTube channel to the stack, and how to re-authorize them later
(spec FR-203–FR-207, FR-1201). Do the "One-time setup" once per installation, then "Add a channel"
for every channel.

> **What is tested.** Every workflow in this runbook is tested automatically against mock Drive and
> mock YouTube (`scripts/run-tests.sh`). Live Drive storage and private YouTube uploads have worked on this
> installation, but the checks in "Verifying live access" have not been recorded yet.

This guide never contains real channel IDs, client IDs or secrets. Values you enter come from your
own Google account and live only in the n8n credential store (encrypted with `N8N_ENCRYPTION_KEY`).

## One-time setup

### 1. Google Cloud project and OAuth client

1. Open <https://console.cloud.google.com/> with the Google account that will own the automation
   (it needs access to Google Drive and to every YouTube channel you will connect).
2. Create a project, for example `ytauto`.
3. **APIs & Services → Library**: enable **YouTube Data API v3** and **Google Drive API**.
4. **Google Auth Platform → Branding** (older consoles: *OAuth consent screen*): user type
   **External**, then fill in every field below and press **Save**. Until Branding is complete,
   **Publish app** in step 5 stays disabled with "To publish your app, you must complete your
   configuration on the Branding page".

   | Field | Value |
   | ----- | ----- |
   | App name, user support email | Your choice; your own email |
   | App logo | Leave empty: a logo requires brand verification |
   | Application home page, privacy policy link, terms of service link | Public `https://` pages on one domain you control (not `localhost`), e.g. two short pages on a free GitHub Pages site `<you>.github.io`: what the app is, and that it only uploads to your own channels and shares no data |
   | Authorized domains | The domain of those links, e.g. `<you>.github.io` |
   | Developer contact information | Your email |
5. **Audience**: under **Publishing status: Testing**, press **Publish app** and confirm the dialog
   (it may mention verification), so the status is **In production**. Do not submit the app for
   verification (clarification 2026-12-02 Q5). An unverified app in production shows an
   "unverified app" warning at every sign-in, which you accept (**Advanced → Go to <app name>**);
   its authorizations do not expire after seven days the way "Testing" ones do.

   No **Publishing status** and no **Publish app** button means the user type is not **External**:
   Google shows neither for **Internal** or **Personal** projects. Internal (offered only to Google
   Workspace accounts) allows only users of your Workspace organization, which usually rules out
   YouTube brand-account channels: change it to External on the same page if the console offers
   that. Personal cannot be changed: create a new project and choose **External** in step 4.
6. **Data Access → Add or remove scopes**: add the scopes
   `https://www.googleapis.com/auth/drive.file`,
   `https://www.googleapis.com/auth/youtube.upload`,
   `https://www.googleapis.com/auth/youtube.force-ssl`.
   They are listed only once step 3 enabled the two APIs in this same project; use the filter box,
   or paste the three lines into **Manually add scopes** at the bottom of the panel, then **Add to
   table**, **Update** and **Save**. Google lists the YouTube scopes as sensitive, which is why
   sign-ins show the unverified-app warning.
7. **Clients → Create client**: type **Web application**. Authorized redirect URI:
   `http://localhost:5678/rest/oauth2-credential/callback` (the n8n editor shows the same URL in
   every OAuth credential as "OAuth Redirect URL"). Keep the client ID and secret in your password
   manager; you will paste them into n8n credentials only.

### 2. YouTube quota numbers

Google gives every project three separate daily YouTube Data API quotas
(<https://developers.google.com/youtube/v3/determine_quota_cost>, checked 2026-12-06). The stack
keeps one bucket per quota in `provider_quotas`:

| Bucket | Methods | Default daily limit | Cost per call |
| ------ | ------- | ------------------- | ------------- |
| `youtube_upload` | `videos.insert` | 100 calls | 1 |
| `youtube_search` | `search.list` (niche research) | 100 calls | 1 |
| `youtube_default` | everything else | 10,000 units | `channels.list`, `videos.list`, `playlistItems.list` 1; `videos.update`, `thumbnails.set` 50; `captions.insert` 400 |

The installed defaults match this table but are marked `confirmed = false` until you check them
against your own project:

1. **APIs & Services → Enabled APIs & services → YouTube Data API v3 → Quotas & System Limits**
   (or **IAM & Admin → Quotas**, filter "YouTube Data API v3"). Read the daily limits. Your project
   may show different numbers, for example after Google granted an extension. The rows map to the
   buckets as follows (per-minute rows do not matter at this volume):

   | Console row | Bucket |
   | ----------- | ------ |
   | Queries per day | `youtube_default` |
   | Video Uploads per day | `youtube_upload` |
   | Search Queries per day | `youtube_search` |
   | Video Batch Get Stats Queries per day | not tracked: the stack charges `videos.list` to `youtube_default`, which only stops it earlier |
2. Compare with the table on the Google page above, then with what the stack holds:

```bash
docker compose exec -T postgres psql -U ytauto -d ytauto -c "SELECT bucket, method, unit_cost, daily_limit, confirmed FROM provider_quotas WHERE provider = 'youtube' ORDER BY bucket, method"
```

3. Correct any row that differs and confirm every row: in the web application open **Settings →
   Providers → Quotas**, or with SQL:

```bash
docker compose exec -T postgres psql -U ytauto -d ytauto -c "UPDATE provider_quotas SET confirmed = true WHERE provider = 'youtube'"
```

A wrong value is changed the same way, for example
`UPDATE provider_quotas SET daily_limit = 200, confirmed = true WHERE provider = 'youtube' AND method = 'videos.insert'`.

`int-youtube` and `int-youtube-research` refuse a call that would exceed its bucket's limit
(`quota_exhausted`) and the call is retried after the quota resets at midnight Pacific time. A full
upload costs 1 call from `youtube_upload` plus 450 units from `youtube_default` (captions 400,
thumbnail 50), so `youtube_default` (about 22 uploads a day) runs out before the 100 uploads do.
More quota is requested with Google's YouTube API Services form
(<https://support.google.com/youtube/contact/yt_api_form>).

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

In the web application open **Settings → General** (<http://localhost:3000/settings?section=general>)
and save each value with its **Save** button:

| Setting | Value |
| ------- | ----- |
| `timezone` | Your IANA time zone, for example `America/Chicago`. Production days, the daily start time, "publish at" times and the overview all use it |
| `operator_name` | The name recorded on every approval |
| `notify_email` | Where failure and review notifications go |
| `web_base_url` | The web application's address used in email links, `http://localhost:3000` unless you changed `WEB_HOST_PORT` |

The same with SQL, if the web application is not running yet (strings are JSON, hence the inner
double quotes):

```bash
docker compose exec -T postgres psql -U ytauto -d ytauto -c "UPDATE settings SET value = '\"America/Chicago\"' WHERE key = 'timezone'"
```

YouTube quotas do not follow this setting: Google resets them at midnight Pacific time, which is
2:00 AM in Chicago, so uploads deferred for quota continue after that hour (`reset_timezone` in
`provider_quotas` stays `America/Los_Angeles`).

## Add a channel

Prerequisites: the channel exists on YouTube (create it by hand at <https://www.youtube.com/>), and
its niche is **approved** in the web application with a **channel name**.

### 0. Channel name

Niche discovery suggests 3 to 5 channel names for every niche. When you press **Approve** on a niche
(Review page or the niche's page) you pick one of them or type another; the page shows the slug it
gives. Until the channel workflow is created (step 1) you can change the name on the niche's page
(**Channel** section); after that the name is locked. A niche approved before channel names existed
has no name yet: set one there. Create the YouTube channel under the same name.

The slug is the name in lowercase, with every run of other characters replaced by one dash (at most
50 characters): "Kitchen Physics" → `kitchen-physics`. A name whose slug or Drive folder name is
already used by a channel or by another niche is refused.

### 1. Adapter workflow and credential

On the niche's page (**Channel** section) press **Create workflow**. n8n (`ui-channel-adapter`):

- creates an empty YouTube credential **youtube-kitchen-physics** limited to the scopes
  `youtube.upload` and `youtube.force-ssl`;
- creates **int-youtube-adapter--kitchen-physics** from the adapter template, bound to that
  credential only, and publishes it;
- stores the workflow on the niche. The button then shows **Workflow created** (disabled) with the
  workflow ID and links to the workflow and the credential in n8n, and the channel name is locked.

If n8n fails part way, what it made is removed again and the page says why; press the button again.
It needs the `n8n-api` credential, which `scripts/setup-credentials.sh` makes once the n8n owner
account exists (installation guide).

**Force change name.** Once the workflow exists (or the channel is registered) only **Force change
name…** on the niche's page renames the channel. The niche, and a registered channel's display name and
slug, get the new name; a new workflow **int-youtube-adapter--&lt;new slug&gt;** is created and
published and the channel uses it; the old workflow is archived in n8n. The YouTube credential is kept
(same name, same sign-in), and Drive folders keep their old names. It is refused while a video of the
channel is in production or waiting to publish. Rename the channel on YouTube yourself.

The script does the same from the command line (for a slug without a niche page, or the test stack):

```bash
scripts/new-channel-adapter.sh kitchen-physics
```

Use the slug shown on the niche's page (lowercase letters, digits, dashes). The script:

- creates an empty YouTube credential **youtube-kitchen-physics** limited to the scopes
  `youtube.upload` and `youtube.force-ssl`;
- writes `workflows/int/int-youtube-adapter--kitchen-physics.json` from the template and imports
  and publishes it;
- prints `adapter_workflow_id=...`. Keep that value for the form.

An adapter created before Milestone 6 lacks the captions and thumbnail uploads: create it again
from the current template (delete the old file and workflow first) and keep the same credential.

(The plan describes duplicating the template by hand in the editor; the script does the same thing
reproducibly and binds the copy to exactly one credential.)

### 2. Sign the credential in to the right channel

1. n8n editor → **Credentials → youtube-kitchen-physics**: paste the client ID and secret.
2. **Sign in with Google**. On Google's account chooser pick the **brand account / channel** you are
   onboarding (not just the Google account), accept the unverified-app warning, allow access.

If the wrong channel is chosen, verification in step 4 fails with `channel_mismatch` and nothing is
ever uploaded through this adapter: every adapter call first checks that the signed-in channel is
the expected one.

### 3. Register the channel

On the niche's page press **Register the channel (n8n form)** (offered once the workflow exists), or open
<http://localhost:5678/form/channel-onboarding> (user `operator` and the password of the
**review-basic-auth** credential) and fill in:

| Field | Value |
| ----- | ----- |
| Display name | Leave empty to use the niche's channel name (step 0). A typed name replaces it. Shown in Drive as `Channels/<Display-Name>` (letters and digits; other characters become dashes). Must be unique |
| Channel slug | Leave empty to derive it from the display name, which gives the slug used in step 1 |
| YouTube channel ID | `UC...` from YouTube Studio → Settings → Channel → Advanced settings |
| Language, voice | Channel language (e.g. `en`) and the ElevenLabs voice ID (letters and digits, not an API key). The voice can be changed later: Settings → Providers → **Audio** |
| Made for kids, allowed formats | Channel production settings |
| Allocation weight | Leave empty for 1 |
| Channel budget and period | Leave empty for no budget of its own. All channel budgets together, as an average per day, cannot exceed the daily cap (Settings → Budget), or the registration is refused |
| Adapter workflow ID | Leave empty to use the niche's workflow from step 1 (the niche page's link fills it in). Type the ID printed by `scripts/new-channel-adapter.sh` only if you used the script |
| Brand logo, brand font | Optional; PNG or JPEG logo, TTF or OTF font; stored in Drive `Brand/` and used in thumbnails and renders |

The second page lists only approved niches that have no channel yet, each with its channel name and
slug; with Display name left empty it lists only niches that have a channel name. Submitting creates the channel
in status **onboarding**, creates `Channels/<Name>/{Brand,Content-Calendar,Daily-Production}` in
Drive, stores the brand files, and records a **niche-to-channel link** waiting for approval.

### 4. Approve and verify

1. Approve the niche-to-channel link in the web application, **Review** page
   (<http://localhost:3000/review>).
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
| `onboarding`, `auth_failed` | The sign-in was revoked or refused | Redo step 2 |
| `onboarding`, `provider_error` ("Unable to sign without access token") | The Google sign-in was never completed: the credential has no token | Redo step 2 until the credential shows **Account connected** |

### 5. Allow custom thumbnails

YouTube lets a channel set its own thumbnails only after the channel is verified: open
<https://www.youtube.com/verify> signed in to **that channel** (it asks for a phone number). Without it, a
**long-form** upload fails at the thumbnail with "The authenticated user doesn't have permissions to upload and
set custom video thumbnails"; a Short continues without its thumbnail. After verifying, press **Retry** on the
video: the file is not uploaded a second time.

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
5. In Google Cloud Console, confirm the YouTube quota limits and costs ("YouTube quota numbers"
   above) and set `confirmed` in `provider_quotas`.

| Date | Check | Result |
| ---- | ----- | ------ |
| — | Live Drive folders, live channel check, mismatch refusal | not run yet |
| — | Live private upload, captions, thumbnail, processing status, privacy change, scheduling | not run yet |
