# AI-Powered YouTube Automation — Project Requirements

## 1. Project objective

Build a complete, reliable, end-to-end YouTube video production and publishing automation system using n8n.

The system should automatically discover content opportunities, research topics, generate scripts, create visual assets, generate voiceovers and captions, render videos, organize all files in Google Drive, and submit videos for human approval before YouTube publishing.

The system must run locally using Docker and be designed for maintainability, reliability, and cost control.

This is primarily an n8n automation project, not a standalone SaaS platform.

## 2. Approved configuration

| Setting                | Requirement                                               |
| ---------------------- | --------------------------------------------------------- |
| Niche discovery        | AI dynamically discovers suitable niches                  |
| Channel structure      | Separate YouTube channels for different approved niches   |
| Daily production       | 3 videos total across all channels                        |
| Initial video mix      | 2 Shorts + 1 long-form                                    |
| Shorts duration        | 30–60 seconds                                             |
| Long-form duration     | 5–10 minutes                                              |
| Visuals                | AI-generated images and selected AI-generated video clips |
| Voiceover              | AI text-to-speech, initially ElevenLabs                   |
| Captions               | SRT, VTT, JSON                                            |
| Orchestration          | Self-hosted n8n                                           |
| Hosting                | Local computer using Docker                               |
| Database               | PostgreSQL                                                |
| File storage           | Google Drive                                              |
| Rendering              | FFmpeg in a dedicated rendering service                   |
| Publishing             | Manual human approval required                            |
| Default upload privacy | Private until explicitly approved for public publishing   |
| Target AI cost         | $5–$10 per video                                          |
| Global daily AI budget | $15–$30                                                   |

The production mix and budget must be configurable.

Three videos per day is a global target across all channels, not three videos per channel. Never generate low-quality content just to meet the target.

## 3. Functional requirements

### A. AI niche discovery and research

- Discover potential YouTube niches dynamically using available research sources.
- Evaluate audience demand, competition, content opportunities, production feasibility, and monetization potential.
- Identify recurring topics and content pillars.
- Maintain research evidence and source references.
- Generate ranked niche recommendations.
- Require human approval before activating a niche or associating it with a new channel.
- Avoid restricting discovery to a predefined list of niches.

### B. Multiple YouTube channels

- Support multiple independent YouTube channels.
- Associate each approved niche with its intended channel.
- Maintain channel-specific configuration, branding, voice settings, language, and content preferences.
- Store the correct YouTube channel ID and secure OAuth credential reference.
- Keep video assets and publishing operations isolated by channel.
- Provide a documented process for adding and authorizing channels.
- Never assume YouTube API can create channels automatically.

### C. Daily video production

- Schedule three total videos per day across all eligible channels.
- Initially target two Shorts and one long-form video.
- Select suitable topics based on niche, audience, and content opportunities.
- Prevent duplicate and substantially repetitive content.
- Support configurable schedules and channel allocations.
- Skip production when no suitable topic is available or the budget is exhausted.

### D. AI video production pipeline

Automate the following stages:

1. Topic discovery.
2. Topic research and source collection.
3. Script generation.
4. Script quality and factual checks.
5. Storyboard generation.
6. Scene and shot planning.
7. AI image generation.
8. Selected AI video clip generation.
9. AI voiceover generation.
10. Caption generation and audio synchronization.
11. Thumbnail generation.
12. YouTube title, description, tags, and metadata generation.
13. FFmpeg video rendering.
14. Technical and content quality validation.
15. Human review and approval.
16. YouTube upload.
17. Upload status and URL tracking.

Use replaceable provider integrations instead of tightly coupling the system to one AI provider.

Initially use ElevenLabs for TTS, with the ability to change providers later.

### E. Google Drive organization

Use Google Drive as the central repository for generated content.

Organize files by channel, production date, and video.

Example:

YouTube-Automation/
Channels/
Channel-Name/
Brand/
Content-Calendar/
Daily-Production/
YYYY-MM-DD/
video-001-topic/
script.md
research_sources.json
storyboard.json
metadata.json
voiceover.mp3
captions.srt
captions.vtt
captions.json
thumbnail.png
final_video.mp4
quality_report.json
cost_report.json
images/
video_clips/
audio/
intermediate/

Every video must have its own directory containing its relevant production artifacts.

Maintain a daily production manifest and a global daily summary.

Use PostgreSQL to track Drive folder IDs, file IDs, video status, and workflow execution state.

### F. Budget and cost controls

- Target $5–$10 per video.
- Enforce a global daily budget of $15–$30.
- Track estimated and actual generation costs.
- Track usage by provider, model, channel, and video.
- Check the remaining budget before expensive generation operations.
- Account for retry costs.
- Prevent channel allocations from exceeding the global budget.
- Stop or use an approved alternative when a budget limit is reached.
- Keep provider pricing configurable rather than hardcoding assumptions.

### G. Local Docker infrastructure

Use Docker Compose to run the required services.

Expected components:

- n8n.
- PostgreSQL.
- Dedicated FFmpeg rendering service.
- Optional Redis if required for n8n queue mode.

Requirements:

- Persistent volumes.
- Health checks and restart policies.
- Environment-based configuration.
- Secure credential handling.
- Internal service networking.
- Database backup and restore.
- Log management.
- Resource limits.
- Recovery after interruptions.
- Documented installation and startup instructions.

Use the simplest architecture that meets the requirements. Do not introduce unnecessary microservices or infrastructure.

### H. Reliability, security, and quality

- Use reusable, modular n8n workflows.
- Include retry handling and failure notifications.
- Prevent duplicate workflow execution and duplicate uploads.
- Maintain execution logs and production status.
- Isolate channel credentials and assets.
- Require human approval before public publishing.
- Validate generated files before uploading.
- Validate video dimensions, duration, audio, and caption synchronization.
- Track production costs.
- Secure API keys and OAuth credentials.
- Document backup and recovery procedures.
- Include tests for critical workflows and integrations.

## 4. Important workflow principles

- n8n is the central automation and orchestration platform.
- PostgreSQL stores structured application and workflow state.
- Google Drive stores generated assets and final deliverables.
- FFmpeg performs video assembly and rendering outside n8n Code nodes.
- AI services perform research, content generation, image generation, video generation, and voiceover.
- Every video must be associated with its intended YouTube channel.
- Human approval is mandatory before public publishing.
- The system must be recoverable when a workflow or external provider fails.

## 5. Scope boundaries

Do not unnecessarily expand the project into:

- A commercial SaaS platform.
- A complex multi-tenant application.
- Enterprise RBAC and extensive administration dashboards.
- Unnecessary microservices.
- Advanced business intelligence systems.
- Complex infrastructure unrelated to local Docker deployment.

A simple administrative or approval interface may be introduced only when it materially improves the workflow.

Prioritize working automation, production quality, reliability, and maintainability.

## Next.js Web Application — Approved Architecture Update

Add a Next.js + TypeScript web application to the existing YouTube automation platform.

### Architecture

- Next.js is the web UI and application API layer.
- n8n remains the central automation and workflow orchestration engine.
- PostgreSQL remains the source of truth.
- FFmpeg remains a dedicated rendering service.
- All services run together through the existing local Docker Compose deployment.
- Google Drive remains the asset storage provider.

### Responsibilities

The Next.js application must provide:

1. Dashboard and production overview.
2. YouTube channel management.
3. AI niche discovery and approval.
4. Topic and content management.
5. Script and storyboard review.
6. Rendered video preview and review.
7. Caption and thumbnail review.
8. Human approval and rejection.
9. Private upload and public publishing approval.
10. Workflow monitoring and production history.
11. Provider configuration and budget settings.

### Integration requirements

- Use authenticated Next.js server-side APIs.
- Communicate with n8n through controlled, authenticated integration endpoints.
- Never expose n8n credentials or administrative APIs to browser code.
- Reuse the existing PostgreSQL database and data model wherever possible.
- Avoid duplicating workflow or production state.
- Keep long-running AI and rendering operations inside n8n and the FFmpeg service.
- Provide workflow status and execution history through the UI.
- Preserve existing workflow behavior and completed implementation.

### Docker deployment

Add Next.js as a separate service in the existing Docker Compose configuration.

Do not replace or unnecessarily restructure existing services, volumes, networks, credentials, or workflows.

### Implementation approach

Integrate Next.js incrementally. Inspect existing implementation before deciding database changes, API contracts, or workflow modifications.

Do not rewrite completed functionality merely to accommodate the UI.


## Operator Admin Dashboard — Approved Update (2026-12-06)

The Operator approved extending the web application into an admin dashboard. This narrows the
"extensive administration dashboards" boundary in section 5 for this dashboard only; enterprise RBAC,
multiple users, advanced business intelligence, data export and external analytics stay out of scope.

The dashboard adds:

1. **Operations controls**: pause and resume all production, run today's plan now, run housekeeping,
   check every channel's authorization, request a database backup, and see the health of the
   database, n8n, the renderer and the backups.
2. **Charts and trends** over the last 7, 30 or 90 days: spend per day (by provider or channel),
   videos produced and failed per day, approval rate and spend per channel.
3. **Admin layout**: sidebar navigation, dark mode, automatic refresh of live pages, searchable and
   paged tables, an event log.
4. **Bulk recovery**: retry or abandon several stopped videos at once. Approvals stay one video at a
   time.

Constraints are unchanged: every change still goes through n8n, the web application keeps its
read-only database access, and no secret reaches the browser (constitution v1.2.0, principle XII).
