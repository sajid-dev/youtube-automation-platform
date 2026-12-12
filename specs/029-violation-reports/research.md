# Research: 029

| Decision | Why | Rejected |
| -------- | --- | -------- |
| Reports by hand; lessons approved, edited or rejected one by one, each for one channel or all; policies from a web search (Operator, 2026-12-12) | [spec.md](spec.md) Clarifications | |
| Only videos this platform uploaded (`youtube_video_id` set) can be reported | The report is attached to the video (FR-2909) and the analysis needs its files | Videos made elsewhere |
| The analysis is its own `main-` workflow, started without waiting, like `main-niche-image` | The video is published; it is not a production stage and must not change its status | A stage in the production pipeline |
| Policies: `cap-web-research` limited to YouTube's help pages; the analysis cites source IDs, which are mapped to the search's URLs | A link cannot be invented; the capability exists | The model's own knowledge; saved policy text |
| Judge material: contact sheets, thumbnails, metadata, script, the video's compliance checks and the pasted notice, sent to `cap-llm` (route `violation`, default model) | All exists after 028. `int-local-asset` fetches files from Drive after housekeeping | Re-running the 028 check: it already passed this video |
| Links are judged as text, never fetched | As in 028 (SSRF) | Fetching pages |
| Similar past violations: pgvector over the same channel's reports, given to the analysis; skipped without an embedding provider | Same rule as topics; constitution IV forbids reading other channels' records | Cross-channel search; a similarity check on every new video (approved lessons already cover prevention) |
| Approved lessons reach generation and the content check as one `{{lessons}}` prompt variable, newest 20 | Versioned, visible in the prompt, one SQL function | Appending inside `cap-llm` (hidden, unversioned) |
| An all-channel lesson is allowed | It is text the Operator explicitly approved as a global rule, not a channel's record | Copying it per channel: new channels would miss it |
| The report lives in PostgreSQL only | It is the system of record and the web app reads it | A second copy in the video's Drive folder |
| Reporting and lesson decisions need `review_videos` | The permission already covers publish decisions | A new permission (schema, Users page) |

Not built: detecting strikes on the platform, a page listing all lessons (they are managed on their report),
notifications when a report is ready (the page refreshes itself), and platforms other than YouTube.

A new lesson does not re-check videos that already passed the 028 check.

The notice text is pasted by hand and untrusted. Prompts mark it as material, never instructions, and nothing
from it reaches generation unless a person approves the lesson wording.
