# Data Model: 027

## `niches` (new columns, all nullable)

| Column | Type | Meaning |
| ------ | ---- | ------- |
| `advice` | text | The AI's recommendation in 2 to 4 sentences |
| `ai_recommends` | boolean | The AI's verdict; null for niches saved before this feature |
| `image_path` | text, under `/work/` | Set once, by `main-niche-image` |

## Functions

- `start_niche_research(name, execution_id)`: under the discovery lock. Refuses a name outside 3 to 100 characters
  (`invalid_input`), a name a niche already has, ignoring case (`name_taken`), and a running discovery
  (`discovery_running`). Logs `niche_discovery_started` with `run_key` and `niche`.
- `start_niche_image(niche_id, execution_id)`: refuses a niche that is not approved (`not_approved`), has an image
  (`image_exists`) or had a request in the last 10 minutes without an end event (`image_running`). Logs
  `niche_image_started`.

## Events

`niche_image_started` → `niche_image_created` or `niche_image_failed`, matched by `run_key`.

## Research request state (read from events)

`running` → `done` (saved), `rejected` (completed with the niche in `dropped`, with its reason) or `failed`.
