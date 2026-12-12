# Feature Specification: Channel management

**Feature ID**: 006 · **Original IDs**: F2, US7 · **Status**: 7 of 9 tasks checked, 2 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

## Clarifications

### Operator decision 2026-12-07 (channel workflow from the niche page)

- Approved decision (not a clarification question): an approved niche's page creates the channel's
  YouTube adapter workflow in n8n with one button (Create workflow), together with the channel's empty
  YouTube sign-in credential; the button is disabled once the workflow exists, and the page shows its
  ID with a link to it in n8n. From then on the channel name is locked: it no longer changes with
  Change the name, and the Register form takes the niche's workflow by itself (registration is offered
  only once the workflow exists). "Force change name" still renames: the niche, and a registered
  channel's display name and slug, get the new name; a new adapter workflow is created and published
  for the new slug and the channel uses it; the old workflow is archived. The YouTube sign-in
  credential is kept, so no new sign-in is needed; Drive folders keep their names. A forced rename is
  refused while a video of the channel is in production or waiting to publish (FR-209, FR-210). The
  workflow is made through n8n's own API, switched on inside the stack for this only, with a key
  limited to creating, publishing and archiving credentials and workflows.

## Requirements

#### F2. Multiple independent YouTube channels

**Purpose**: run several channels, one per approved niche, without mixing their data, branding,
files, or uploads.

**Inputs**: Operator-created YouTube channel; channel authorization; channel settings.
**Outputs**: registered channel record with YouTube channel ID, credential reference, Drive folder
tree, and settings; eligibility status.

**Functional requirements**

- **FR-201**: System MUST support any number of independent channels.
- **FR-202**: System MUST link each approved niche to exactly one channel, and each channel to
  exactly one active niche.
- **FR-203**: System MUST store per-channel settings: name, YouTube channel ID, credential
  reference, branding (logo, colors, fonts, intro/outro if any), voice settings, language, content
  preferences, audience setting (made for kids or not), allowed formats, allocation weight, and an
  optional channel budget for a day, month or year (FR-1411).
- **FR-204**: System MUST create and record the channel's Drive folder tree on onboarding (see F11).
- **FR-205**: System MUST verify, before marking a channel eligible and before every upload, that
  the authorized account is the channel's stored YouTube channel ID.
- **FR-206**: The repository MUST include a documented procedure for creating a channel by hand,
  authorizing it, and registering it. The procedure MUST cover setting up the Operator's own Google
  sign-in app in "In production" status without Google verification, accepting the
  "unverified app" warning, and choosing the correct channel during authorization.
- **FR-207**: System MUST check every channel's authorization and the Drive authorization before
  each daily plan; an expired or revoked authorization makes the channel ineligible and notifies
  the Operator with the re-authorization steps.
- **FR-208**: The Operator MUST be able to pause and resume a channel.
- **FR-209**: System MUST suggest 3 to 5 channel names for each recommended niche, let the Operator
  choose one of them or type another when approving the niche and change it until the channel's
  workflow is created or a channel is registered for the niche (after that only with FR-210's forced
  rename), refuse a name whose slug or Drive folder name is already used by a
  channel or by another niche's chosen name, and use the chosen name as the display name (and the
  source of the slug) of the channel onboarded for the niche unless the Operator types other values.
  On the Operator's request the system MUST suggest up to 5 more names for a recommended niche or an
  approved niche without a channel, avoiding the niche's earlier suggestions and names in use, run at
  most one such request per niche at a time, count its cost against the niche discovery budget, and
  keep at most 10 suggestions per niche, newest first.
- **FR-210**: For an approved niche with a chosen channel name, System MUST let the Operator create
  the channel's YouTube adapter workflow in n8n from the niche's page, once: an empty YouTube sign-in
  credential for the channel (unless the niche already has one) and the adapter workflow bound to it
  and published, both named for the channel's slug. Registering the niche's channel MUST use that
  workflow unless the Operator types another. The Operator MUST be able to force a new channel name
  after that: the niche, and its registered channel's display name and slug, take the new name; a new
  adapter workflow for the new slug is created and published and the channel uses it; the old one is
  archived; the YouTube credential is kept. A forced rename MUST be refused while a video of the
  channel is in production or waiting to publish, or when the name is unchanged or taken. When n8n
  fails part way, what was made for the request MUST be removed again and nothing recorded.

**Business rules**

- **BR-201**: The system never creates YouTube channels; the Operator creates them by hand.
- **BR-202**: Each channel uses its own authorization; one channel's credential is never used for
  another.
- **BR-203**: Every video, asset, cost record, approval, and upload belongs to exactly one channel.
- **BR-204**: Channel settings are never filled from another channel's settings.

**Failure scenarios**: authorization expired or revoked (channel becomes ineligible, Operator
notified); authorized account does not match stored channel ID (registration or upload refused);
Drive folder creation fails (onboarding incomplete, channel stays ineligible).

**Acceptance criteria**

- **AC-201**: With two channels, every video, file, cost, and upload is attributable to exactly one
  channel, and no file of one channel exists in another channel's folders.
- **AC-202**: An attempted upload using a mismatched authorization is refused and reported 100% of
  the time.
