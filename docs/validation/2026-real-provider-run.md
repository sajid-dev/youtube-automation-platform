# Real-provider validation (T109)

**Status: NOT RUN.** No live provider, Google Drive, YouTube or mail call has been made. This file is
the record to fill in. It needs the Operator's own accounts, keys and one private test channel;
nothing in the repository supplies them.

Set low caps first (for example 2 USD per Short, 5 USD per day). Scenarios are in
[quickstart.md](../../specs/001-youtube-automation-pipeline/quickstart.md).

| Step | Check | Result | Notes |
| ---- | ----- | ------ | ----- |
| V8 | Prices, credentials and caps entered; Drive check OK | not run | |
| V9 | Niche discovery: ranked list with scores and evidence, cost within cap | not run | |
| V10 | Channel onboarded and verified; wrong adapter refused | not run | |
| V11 | On-demand Short produced; email; review page plays it; captions in sync; cost within cap | not run | |
| V12 | Approved "keep private": private on the test channel with metadata, captions, synthetic-content setting; one upload | not run | |
| V13 | Backup taken and restored into a fresh stack | not run | |

## Items marked "verify at setup" in research.md

| Item | Observed | Matches the assumption? |
| ---- | -------- | ----------------------- |
| YouTube quota costs and limits | | |
| `publishAt` and private-upload behavior | | |
| Thumbnails on Shorts | | |
| fal.ai endpoints, request fields and billing units | | |
| ElevenLabs timestamps and request stitching | | |
| Claude web search tool version and pricing | | |
| Server-side refusal fallback (not implemented) | | |

## Costs and timings

| Video | Cost (USD) | Cap | Start → ready for review |
| ----- | ---------- | --- | ------------------------ |
