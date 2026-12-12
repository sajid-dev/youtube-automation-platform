# Research: 027

| Decision | Why | Rejected |
| -------- | --- | -------- |
| Research a typed niche with `main-niche-discovery` (input `niche`), with prompt `niche/research_one` in place of `niche/candidates` | Reuses sources, YouTube statistics, scoring, channel names, budget, events and the duplicate check | A second workflow copying those steps (II) |
| A typed niche is saved even when the AI does not recommend it; the verdict is shown | The Operator asked for it and still approves or rejects it | Dropping it, which leaves only an error |
| It still needs 3 evidence sources, 3 example topics and 3 to 7 pillars (AC-101) | The table requires topics and pillars, and a niche without evidence gives nothing to judge | Looser rules for typed niches |
| No row until research succeeds; progress and failure are read from events | `niches` requires scores and pillars | A "pending" status and nullable columns |
| Insights are the existing scores, pillars, topics and evidence, plus `advice` and `ai_recommends` from `niche/evaluate.v3` | The page already shows the rest | A separate insights step |
| Channel names come from the evaluation, with "more names" as today | FR-2702 is already met | A new name prompt |
| New workflow `main-niche-image` calls `cap-image` (16:9, 1280×720) after approval, plus a button for a failed or earlier approval | One paid image per approved niche | An image for every recommendation |
| The file is `/work/niches/<id>.png`, path on `niches` | `assets` rows need a video and a channel | An assets row; Drive upload |
| Fonts move to 020 (FR-2007) | It already asks for them | Planning them twice |

To confirm while implementing: `cap-image` accepts `video_id` null for `_global`, and `ops-housekeeping` leaves
`/work/niches` alone.
