# Tasks: Custom Niches and Niche Research

**Feature ID**: 027 · **Spec**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md)

The spec has no user stories, so its requirements are grouped as two:

- **US1 (P1)**: type a niche and get it researched, scored and named, ready to approve (FR-2701–2704).
  Test: enter a niche; it appears as `recommended` with advice and channel names.
- **US2 (P2)**: an approved niche gets an image (FR-2705). Test: approve a niche; its image appears on its page.

Tests are written with each story and run at the end, with the other features.

## Foundation

- [ ] T170 Add `db/migrations/20261212000038_custom_niches.sql` with `migrate:up` and `migrate:down`: the columns in [data-model.md](data-model.md) (`niches.advice`, `niches.ai_recommends`, `niches.image_path`), `start_niche_research`, `start_niche_image`, and the `settings.prompt_versions` entries `niche/research_one` 1, `niche/evaluate` 3 and `niche/image` 1

## US1: research a typed niche

- [ ] T171 [P] [US1] Test `start_niche_research` (each refusal and the logged event) in `tests/db/test_custom_niches.py`
- [ ] T172 [P] [US1] Add `prompts/niche/research_one.v1.md`: the rules of `candidates.v1.md` for the one niche `{{niche}}` in `{{language}}`, extracted with `niche/candidates_extract`
- [ ] T173 [P] [US1] Add `prompts/niche/evaluate.v3.md` and `evaluate.v3.schema.json`: v2 plus a required `advice` string of 2 to 4 sentences
- [ ] T174 [P] [US1] Add `advice` to `fixtures/llm/niche/evaluate.json`, and a `niche/research_one` fixture under `fixtures/web_research/niche/` as `fixtures/README.md` describes
- [ ] T175 [US1] In `workflows/main/main-niche-discovery.json`: accept `niche`; use `niche/research_one` for it; in `Select niches` keep the typed name and do not drop it for "not recommended"; in `Save niches` store `advice` and `ai_recommends` ([data-model.md](data-model.md) `niches.advice`, `niches.ai_recommends`) for every niche; put `niche` in the started, completed and failed events; update the description
- [ ] T176 [US1] In `workflows/ui/ui-review-decision.json`, add `research_niche` to `Check action` and route it through `Start discovery` (calling `start_niche_research`) and `Run discovery` (passing `niche`), adding no node
- [ ] T177 [US1] Add the `research_niche` body to `web/src/server/schemas.ts` ([contract](contracts/niche-research.md)), with a case in `web/tests/schemas.test.ts`
- [ ] T178 [US1] In `web/src/server/queries/niches.ts` add `advice`, `ai_recommends` and the latest research request state ([data-model.md](data-model.md))
- [ ] T179 [US1] Add `web/src/components/custom-niche-form.tsx` (one field, confirm naming the discovery budget) and show it with the request state on `web/src/app/niches/page.tsx`
- [ ] T180 [US1] Show the verdict and advice on `web/src/app/niches/[id]/page.tsx`
- [ ] T181 [US1] Add the typed-niche path (saved, refused name, rejected for too little evidence) to `tests/e2e/test_niche_discovery.py`

## US2: niche image

Needs the migration (T170). Independent of US1: a discovered niche can be approved and get an image.

- [ ] T182 [P] [US2] Test `start_niche_image` (each refusal and the logged event) in `tests/db/test_custom_niches.py`
- [ ] T183 [P] [US2] Add `prompts/niche/image.v1.md`: a 16:9 picture that stands for the niche, with no text, logos or real people
- [ ] T184 [US2] Add `workflows/main/main-niche-image.json` ([contract](contracts/niche-research.md)): `int-prompt`, `cap-image` for `_global` with `video_id` null, 1280×720, to `/work/niches/<id>.png`; set `niches.image_path`; log `niche_image_created` or `niche_image_failed`; assign the error workflow
- [ ] T185 [US2] Confirm `workflows/cap/cap-image.json` accepts `video_id` null and `workflows/ops/ops-housekeeping.json` leaves `/work/niches` alone; change either if not
- [ ] T186 [US2] In `workflows/ui/ui-review-decision.json`, start the image after a niche approval and for `generate_niche_image`, through the existing `main-niche-names` start chain, adding no node; a refused start never fails the approval
- [ ] T187 [US2] Add the `generate_niche_image` body to `web/src/server/schemas.ts`, with a case in `web/tests/schemas.test.ts`
- [ ] T188 [US2] Add `web/src/app/api/niches/[id]/image/route.ts` using `resolveWorkFile`, and `image_path` to `web/src/server/queries/niches.ts`; test refusal without a session in `tests/web/test_niches.py`
- [ ] T189 [US2] On `web/src/app/niches/[id]/page.tsx` show the image, or "Generate image" for an approved niche without one, with the failure of the latest request
- [ ] T190 [US2] Add approval-makes-image and refused-image cases to `tests/e2e/test_niche_discovery.py`

## Finish

- [ ] T191 [P] Document both actions in `specs/012-human-approval-and-stories/contracts/review-webhooks.md` and the Niches page in `docs/runbooks/web-app.md`
- [ ] T192 Run `scripts/check_workflows.py workflows`, then typecheck and lint in `web/`
- [ ] T193 At the final test run: `scripts/run-tests.sh` and [quickstart.md](quickstart.md)

## Order

T170 → US1 → US2 → Finish. `[P]` tasks touch separate files: T171–T174 together, then T175–T181 in order;
T182 and T183 together, then T184–T190 in order. US1 alone is a usable first delivery.

## Requirements Coverage

| Spec feature | Tasks |
| ------------ | ----- |
| Custom niches (FR-2701–2704) | T170–T181, T191–T193 |
| Niche image (FR-2705) | T170, T182–T190 |
| Fonts (FR-2706) | moved to 020 |
