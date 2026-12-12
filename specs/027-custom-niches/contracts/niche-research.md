# Contracts: 027

## `POST /api/actions` → `ui-review-decision`

| Body | Answer |
| ---- | ------ |
| `{action: "research_niche", niche_name}` | 202 `{run_key}`; 400 `invalid_input`; 409 `name_taken`, `discovery_running` |
| `{action: "generate_niche_image", subject_id}` | 202 `{run_key}`; 409 `not_approved`, `image_exists`, `image_running` |

A niche approval also starts the image. A failed image never undoes or fails the approval.

## `main-niche-discovery`

Input gains `niche` (text, optional). With it: one candidate, the saved name is the typed one, and "not
recommended" does not drop it. Without it: unchanged.

## `main-niche-image` (new)

Input `{niche_id, run_key, dry_run?}`. Output `{ok, niche_id, image_path, error}`. Calls `cap-image` for channel
`_global` with prompt `niche/image`. Error workflow and events as `main-niche-names`.

## `GET /api/niches/{id}/image`

Session required. `image/png`; 404 `not_found` without an image or file, 403 `path_not_allowed` outside `/work`.

## Pages

- Niches: a form with one field (the niche) and a confirm that names the discovery budget; the state of the latest
  research request.
- Niche detail: advice and verdict, the image, and "Generate image" for an approved niche without one.
