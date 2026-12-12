# Feature Specification: Niche discovery and topic research

**Feature ID**: 005 · **Original IDs**: F1, US7 · **Status**: 9 of 15 tasks checked, 6 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

## Clarifications

### Operator decision 2026-12-06 (channel names per niche)

- Approved decision (not a clarification question): niche discovery suggests 3 to 5 channel names
  for every recommended niche. The Operator picks one of them, or types another, when approving the
  niche, and may change it until a channel is registered for the niche. Channel onboarding uses the
  chosen name as the channel's display name and derives the slug from it unless the Operator types
  other values in the onboarding form (FR-209). Later the same day: the Operator can ask the AI for
  more names for a recommended niche, or an approved one without a channel, with a button on the
  niche's page; new names are added to the earlier ones (at most 10 kept). 2026-12-07: the approved
  niche's page opens the n8n onboarding form with that niche and its chosen name and slug filled in,
  so the form skips the niche choice (FR-209).

### Operator decision 2026-12-07 (lower AI cost)

- Approved decision (not a clarification question): one niche discovery run cost $0.78, $0.62 of it
  one web research call whose search results are read back as input tokens. To lower the cost
  without changing the outcome: web research runs on Claude Sonnet 5.5 and extraction (research
  notes to structured data) on Claude Haiku 5.5 at low effort, each through its own model route;
  evaluation, scripts and checks stay on Claude Opus 5.5. Discovery makes at most 3 searches and
  drops candidates that mean the same as a known niche before evaluating them (FR-111). A video's
  research reuses the channel's earlier research on a topic of similar meaning and then searches
  less (FR-112). Calls with short answers reserve a smaller output budget (FR-1410). The meaning
  checks use the vector database and need an active embedding provider; without one, discovery and
  research work as before.

## User Scenarios & Testing

### User Story 7 - Discover niches and set up channels (Priority: P3)

The Operator asks the system (or lets it run on a schedule) to research possible niches without a
fixed list. The system returns ranked recommendations with evidence. The Operator approves a niche
and either links it to an existing authorized channel or creates a new YouTube channel by hand and
onboards it with the documented procedure.

**Why this priority**: needed to start and expand, but happens far less often than daily
production.

**Independent Test**: run niche discovery, confirm a ranked list with scores, evidence, and sources
is produced; approve one, link it to a channel, and confirm the channel becomes eligible for
production.

**Acceptance Scenarios**:

1. **Given** discovery is run, **When** it completes, **Then** the Operator receives ranked niche
   recommendations, each with scores on all evaluation criteria, content pillars, example topics,
   and source references.
2. **Given** a recommended niche, **When** the Operator has not approved it, **Then** no channel
   produces content for it.
3. **Given** an approved niche needs a new channel, **When** the Operator follows the onboarding
   procedure, **Then** the channel is registered with its YouTube channel ID, its own credential
   reference, and its own Drive folder tree, and becomes eligible after authorization is verified.
4. **Given** a recommended niche with suggested channel names, **When** the Operator approves it
   with one of the names or a typed one, **Then** the niche keeps that channel name, the name can
   change until a channel is registered for the niche, and onboarding without a typed display name
   registers the channel under that name and its slug.

---

## Requirements

#### F1. AI niche discovery and topic research

**Purpose**: find niches worth a channel, and pick and research a good topic for each video.

**Inputs**: discovery request (on demand or scheduled); available research sources; existing
niches, channels, and content history; approved budget.
**Outputs**: ranked niche recommendations with scores, rationale, content pillars, example topics,
suggested channel names, and evidence; per-video selected topic with collected research sources (`research_sources.json`).

**Functional requirements**

- **FR-101**: System MUST discover candidate niches dynamically, without restricting candidates
  to a predefined niche list, using two research sources: public YouTube data (search results,
  view counts, upload frequency, channel subscriber counts) and an AI model with built-in web
  search that returns cited sources.
- **FR-102**: System MUST score each candidate niche on audience demand, competition, content
  opportunity, production feasibility (can be made with AI visuals and voiceover alone), and
  monetization potential, and MUST record the rationale for each score.
- **FR-103**: System MUST identify recurring topics and 3–7 content pillars for each recommended
  niche.
- **FR-104**: System MUST keep the evidence and source references (with retrieval date) behind
  each recommendation.
- **FR-105**: System MUST produce a ranked list of niche recommendations and notify the Operator.
- **FR-106**: Discovery MUST run on demand and MAY run on a configurable schedule.
- **FR-107**: For each slot, System MUST generate candidate topics from the channel's approved
  niche and content pillars and select the best candidate by audience interest, content
  opportunity, and fit with the format (Short or long-form).
- **FR-108**: System MUST collect sources for the selected topic and store them with the video.
- **FR-109**: System MUST reject candidate topics that duplicate or closely repeat the channel's
  published, in-progress, or rejected topics (similarity above a configured threshold).
- **FR-110**: Research MUST stay within YouTube's daily query quota; when the quota is reached,
  research pauses until it resets and reports partial results as partial.
- **FR-111**: Discovery MUST make at most 3 web searches per run and MUST NOT evaluate a candidate
  that means the same as a niche already known (cosine similarity of the name embeddings at or
  above `semantic_similarity_threshold`), except a recommended niche of the same name, which a run
  refreshes; the run lists each dropped candidate with the niche it matched.
- **FR-112**: A video's research MUST offer the channel's earlier research (last 365 days) on topics
  of similar meaning (topic embeddings, cosine similarity at least 0.75, at most 3 videos) to the
  model with the pages behind each fact, and then make at most 2 web searches; a reused page counts
  as a source only when the new research cites it, and niches flagged `fast_changing` always
  research afresh.

**Business rules**

- **BR-101**: A niche cannot produce content until the Operator approves it (see F12).
- **BR-102**: Niches that require on-camera people, or whose content is high-risk advice (medical,
  legal, financial), MUST be flagged and scored low on feasibility; they are not silently excluded.
- **BR-103**: Discovery and topic research costs are recorded and count toward the global daily
  budget (see F14).
- **BR-104**: Each factual topic MUST have at least 2 independent sources; otherwise it is not
  selected.

**Failure scenarios**: research sources unavailable (retry, then report partial results clearly
marked); no candidate passes scoring (report "no recommendation" rather than lowering standards);
no topic passes selection (skip slot with reason).

**Acceptance criteria**

- **AC-101**: Every recommendation shows all five scores, rationale, pillars, at least 3 example
  topics, and at least 3 source references.
- **AC-102**: Over 90 days, no channel has two videos whose topics exceed the similarity
  threshold.
- **AC-103**: Every produced video has a stored list of at least 2 sources.
