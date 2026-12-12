# Specification index

One directory per feature, each with `spec.md`, `plan.md` and `tasks.md`. The constitution stays in [.specify/memory/constitution.md](../.specify/memory/constitution.md). The single pre-split documents are in [archive/001-youtube-automation-pipeline/](archive/001-youtube-automation-pipeline/spec.md) and are not maintained.

Status counts task checkboxes. A checked task is not proof that its tests pass.

| Feature | Name and purpose | Original IDs | Status |
| --- | --- | --- | --- |
| [000](000-platform-foundation/spec.md) | **Platform foundation**: Shared architecture, data model, conventions, cross-feature workflow | Shared; US2; SC-001–012 | 14 of 15 tasks checked, 1 open |
| [001](001-local-docker-infrastructure/spec.md) | **Local Docker infrastructure**: Compose stack, secrets, health, backups | F15, US1 | 7 of 8 tasks checked, 1 open |
| [002](002-ai-provider-integrations/spec.md) | **AI provider integrations**: Replaceable text and web-research capabilities | Constitution VI; plan §6 | 3 of 4 tasks checked, 1 open |
| [003](003-topic-embeddings/spec.md) | **Topic embeddings**: pgvector meaning check for topics | Phase 9 | 4 of 4 tasks checked |
| [004](004-budget-and-cost/spec.md) | **Budget and cost**: Reservations, caps, cost ledger, model usage | F14, US4 | 5 of 8 tasks checked, 3 open |
| [005](005-niche-discovery/spec.md) | **Niche discovery and topic research**: Find niches, suggest names, pick and research topics | F1, US7 | 9 of 15 tasks checked, 6 open |
| [006](006-channel-management/spec.md) | **Channel management**: Independent channels, onboarding, per-channel adapters | F2, US7 | 7 of 9 tasks checked, 2 open |
| [007](007-daily-scheduling/spec.md) | **Daily scheduling**: Daily plan, allocation, production tick | F3, US6 | 4 of 4 tasks checked |
| [008](008-script-and-storyboard/spec.md) | **Script and storyboard**: Formats, script, fact check, storyboard | F4, F5 | 4 of 4 tasks checked |
| [009](009-media-voice-thumbnails/spec.md) | **Media, voice and thumbnails**: Images, clips, voiceover, captions, thumbnail, metadata | F6, F7, F8 | 15 of 15 tasks checked |
| [010](010-rendering-and-quality/spec.md) | **Rendering and quality validation**: FFmpeg renderer and quality gate | F9, F10 | 11 of 11 tasks checked |
| [011](011-drive-assets/spec.md) | **Google Drive assets**: Folder tree, manifests, daily summary | F11 | 5 of 5 tasks checked |
| [012](012-human-approval-and-stories/spec.md) | **Human approval and stories**: Story approval and video approval gates | F12, US3, FR-1722–1727 | 8 of 10 tasks checked, 2 open |
| [013](013-youtube-publishing/spec.md) | **YouTube publishing**: Upload and publish after approval | F13 | 5 of 5 tasks checked |
| [014](014-failure-recovery/spec.md) | **Failure handling and recovery**: Retries, recovery actions, housekeeping, alerts | F16, US5 | 5 of 6 tasks checked, 1 open |
| [015](015-web-operator-console/spec.md) | **Web operator console**: Signed-in pages and APIs over n8n webhooks | F17, US8 | 17 of 24 tasks checked, 7 open |
| [016](016-web-admin-dashboard/spec.md) | **Web admin dashboard**: Operations, trends, bulk recovery, overview | Constitution XII; Phase 8 | 8 of 10 tasks checked, 2 open |
| [017](017-web-accounts-permissions/spec.md) | **Web accounts and permissions**: Sign-up and per-task permissions | FR-1719–1721, AC-1708–1709 | 0 of 1 tasks checked, 1 open |
| [018](018-quality-testing-and-docs/spec.md) | **Quality, testing and docs**: Test entry point, lint, gates, traceability, project docs | Constitution XI | 6 of 9 tasks checked, 3 open |

## Enhancements

These have `spec.md` only. Run `/speckit-clarify`, then `/speckit-plan` and `/speckit-tasks`.
Test performance (§15) is part of 018.

| Feature | Name | Source | Status |
| --- | --- | --- | --- |
| [019](019-social-platforms/spec.md) | **Social Media Platform Integration** | §1 | Specified, not planned |
| [020](020-generation-settings-channel-types/spec.md) | **Video and Audio Generation Settings** | §2 | Specified, not planned |
| [021](021-story-duplicate-prevention/spec.md) | **Vector Database and Duplicate Story Prevention** | §3 | Specified, not planned |
| [022](022-integration-status/spec.md) | **Credentials and Authentication Management** | §4 | Specified, not planned |
| [023](023-settings-search-script-docs/spec.md) | **Settings Improvements and Documentation** | §5 | Specified, not planned |
| [024](024-drive-verified-cleanup/spec.md) | **Google Drive Storage and Local File Cleanup** | §6 | Specified, not planned |
| [025](025-channel-branding/spec.md) | **Channel Creation and Branding** | §7 | Specified, not planned |
| [026](026-videos-page/spec.md) | **Video Management Page** | §8 | Planned, not implemented (0 of 7 tasks) |
| [027](027-custom-niches/spec.md) | **Custom Niches and Niche Research** | §9 | Implemented, 12 of 24 tasks checked (end-to-end tests not run) |
| [028](028-content-compliance/spec.md) | **Content Compliance and Safety Checks** | §10 | Specified, not planned |
| [029](029-violation-reports/spec.md) | **Video Strike and Violation Reporting** | §11 | Specified, not planned |
| [030](030-model-catalog/spec.md) | **AI Model and Provider Management** | §12 | Specified, not planned |
| [031](031-story-upload-analysis/spec.md) | **Story Upload, Analysis, and Improvement** | §13 | Specified, not planned |

## Dependencies

Hard means the feature cannot work without it. 000 holds the shared data model and conventions; 001 the shared runtime; 004 the shared budget guard every paid call goes through. The web features call n8n; n8n features never call the web application.

| Feature | Hard | Optional or integration |
| --- | --- | --- |
| 000 | none | — |
| 001 | 000 | — |
| 002 | 000, 001, 004 | providers: Anthropic, fal.ai, ElevenLabs, OpenAI, Voyage |
| 003 | 000, 001, 002, 004 | OpenAI or Voyage |
| 004 | 000, 001 | — |
| 005 | 000, 002, 004 | 003 (research memory); YouTube public data |
| 006 | 000, 011, 013 | 005 (approved niche); n8n API |
| 007 | 000, 004, 006 | 005 (topics) |
| 008 | 000, 002, 004, 007 | 005 |
| 009 | 000, 004, 008 | fal.ai, ElevenLabs, Google |
| 010 | 000, 001, 009 | 003 (duplicate check) |
| 011 | 000, 001 | Google Drive |
| 012 | 000, 008, 010, 011 | 015 (the pages that record decisions) |
| 013 | 000, 012 | YouTube Data API; 004 (quota) |
| 014 | 000 | SMTP |
| 015 | 000, 001, 004, 005, 006, 012 | 013, 014 |
| 016 | 015 | 014 |
| 017 | 015 | — |
| 018 | 001 | all features (verifies them) |

## Open conflicts (not resolved by the split)

1. Constitution XII says user accounts and roles are out of scope; FR-1719–1721 and T162 (017) implement them.
2. Constitution XII limits dashboard charts to 90 days; FR-1714 and T156 (015) allow up to 3 years.
3. Most tasks of the 2026-12-07 decisions are implemented but unchecked because their tests were not run.
4. The open questions in [000 spec](000-platform-foundation/spec.md) still have only working defaults.
5. Enhancement 020 (durations, music-only) conflicts with the constitution's quality gate.

## Where old names point

Code comments cite documents by short name. They resolve as follows:

| Short name | Now in |
| --- | --- |
| `contracts/renderer-api.yaml` | [010-rendering-and-quality/contracts/renderer-api.yaml](010-rendering-and-quality/contracts/renderer-api.yaml) |
| `contracts/review-webhooks.md` | [012-human-approval-and-stories/contracts/review-webhooks.md](012-human-approval-and-stories/contracts/review-webhooks.md) |
| `contracts/web-app.md` | [015-web-operator-console/contracts/web-app.md](015-web-operator-console/contracts/web-app.md) |
| `contracts/capabilities.md` | [002-ai-provider-integrations/contracts/capabilities.md](002-ai-provider-integrations/contracts/capabilities.md) |
| `contracts/artifacts.md` | [011-drive-assets/contracts/artifacts.md](011-drive-assets/contracts/artifacts.md) |
| `contracts/stage-workflow.schema.json` | [000-platform-foundation/contracts/stage-workflow.schema.json](000-platform-foundation/contracts/stage-workflow.schema.json) |
| `data-model.md` | [000-platform-foundation/data-model.md](000-platform-foundation/data-model.md) |
| `research.md` | [000-platform-foundation/research.md](000-platform-foundation/research.md) |
| `quickstart.md` | [000-platform-foundation/quickstart.md](000-platform-foundation/quickstart.md) |
| `plan.md §1–§3` | [000 plan](000-platform-foundation/plan.md) |
| `plan.md §4` | [011 plan](011-drive-assets/plan.md) |
| `plan.md §5` | [013 plan](013-youtube-publishing/plan.md) |
| `plan.md §6` | [002 plan](002-ai-provider-integrations/plan.md) |
| `plan.md §7` | [009 plan](009-media-voice-thumbnails/plan.md) |
| `plan.md §8` | [010 plan](010-rendering-and-quality/plan.md) |
| `plan.md §9` | [004 plan](004-budget-and-cost/plan.md) |
| `plan.md §10` | [012 plan](012-human-approval-and-stories/plan.md) |
| `plan.md §11` | [014 plan](014-failure-recovery/plan.md) |
| `plan.md §12` | [001 plan](001-local-docker-infrastructure/plan.md) |
| `plan.md §13` | [018 plan](018-quality-testing-and-docs/plan.md) |
| `plan.md §14` | [015 plan](015-web-operator-console/plan.md) |

## Working on one feature

`.specify/feature.json` names the active feature. Set `feature_directory` to the directory you are working on before running `/speckit-plan`, `/speckit-tasks` or `/speckit-implement`. Requirement traceability across all features is generated into [docs/traceability.md](../docs/traceability.md) by `scripts/make-traceability.py`.
