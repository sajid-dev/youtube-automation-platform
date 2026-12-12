# Implementation Plan: AI provider integrations

**Feature ID**: 002 · **Original IDs**: Constitution VI; plan §6 · **Status**: 3 of 4 tasks checked, 1 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

Shared architecture, technical context, constitution check, decisions and risks are in the [foundation plan](../000-platform-foundation/plan.md).

### 6. AI provider integration boundaries

```mermaid
flowchart LR
  S["stage-* workflow"] -->|capability request| C["cap-* workflow"]
  C --> CFG[("provider_configs<br/>provider_pricing")]
  C -->|reserve| B["int-budget<br/>budget_reserve()"]
  C -->|provider = claude / fal / elevenlabs| P["HTTP Request<br/>(provider credential)"]
  C -->|provider = mock| F["fixtures"]
  C -->|settle| B
  C -->|normalized result:<br/>output, provider, model,<br/>usage, cost, prompt_version| S
```

- Stages pass capability requests only (e.g. "image, 9:16, prompt, scene 4"), never provider
  names.
- Each capability owns: provider selection (channel override → global default), request
  shaping, timeouts, retryable/non-retryable mapping, cost calculation, budget calls, and the mock
  branch. Adding a provider = a new branch in one capability workflow plus configuration rows.
- Approved fallbacks are listed in `provider_configs.fallback_for`; a capability uses one only when
  the primary fails permanently or does not fit the budget. Claude's server-side refusal fallback
  is off by default; a route may enable it only when its fallback model is configured as an
  approved alternative with pricing, and costs are settled against the model the response reports.
- Prompts: `prompts/<capability-or-stage>/<name>.v<N>.md`; the active version per prompt is a
  setting; `int-prompt` returns text and version, and the version is stored on each asset.
