# MASTER TASK: Complete Spec Kit Project Modularization

## Role

Act as a Principal Software Architect, Senior Spec-Driven Development Engineer, and Spec Kit Specialist.

## Objective

Refactor the entire existing Spec Kit project into a modular, feature-oriented specification architecture.

The existing application has already undergone specification and implementation work. Preserve all completed implementation, architectural decisions, requirements, and functionality.

This is a specification restructuring exercise, NOT an application rewrite.

# PHASE 1 — Complete Project Discovery

Inspect the entire repository.

Analyze:

- Existing Spec Kit configuration.
- Project constitution.
- All existing feature specifications.
- Requirements and user stories.
- Technical implementation plans.
- Task breakdowns and completion status.
- Architecture and design documents.
- Database schemas and migrations.
- API contracts.
- Existing source code.
- Tests and integration workflows.
- Completed, partially completed, and pending features.

Do not assume that documentation accurately reflects the current implementation. Cross-check specifications against the source code and tests.

# PHASE 2 — Feature Decomposition

Identify logical feature boundaries.

Separate:

1. Global engineering principles.
2. Shared application architecture.
3. Shared infrastructure and services.
4. Independent business features.
5. External integrations.
6. Cross-feature workflows.
7. Testing and quality requirements.

Every feature should have a clearly defined responsibility.

Avoid:

- Oversized specifications.
- Excessively granular specifications.
- Duplicated requirements.
- Circular dependencies.
- Unnecessary technical coupling.

# PHASE 3 — Design the New Structure

Propose a modular specification structure.

Use the existing Spec Kit conventions and templates.

Each independent feature should have its own:

- spec.md
- plan.md
- tasks.md

Where applicable, include supporting contracts, research, data models, and design documentation.

Maintain a centralized project constitution.

Create a specification index documenting:

- Feature ID.
- Feature name.
- Purpose.
- Dependencies.
- Implementation status.
- Original specification references.

# PHASE 4 — Requirement Traceability

Create a complete requirement traceability matrix.

Map:

Original requirement → New specification → Implementation files → Tests → Status

Ensure:

- Every original requirement is accounted for.
- Completed requirements remain completed.
- Partially completed requirements remain accurately identified.
- Pending requirements are preserved.
- No requirements are silently removed or rewritten.
- Existing architectural decisions remain traceable.

# PHASE 5 — Dependency Management

Create a feature dependency map.

Distinguish:

- Hard dependencies.
- Optional dependencies.
- Shared infrastructure dependencies.
- Integration dependencies.

Avoid creating artificial dependencies between independent features.

Ensure shared components have a single source of truth.

# PHASE 6 — Safe Specification Migration

Only after presenting the proposed structure and receiving approval:

1. Create the new modular specification directories.
2. Migrate requirements into the appropriate specifications.
3. Preserve original feature IDs and references wherever practical.
4. Update cross-references and documentation.
5. Preserve completed task statuses.
6. Retain historical implementation decisions.
7. Archive superseded documentation rather than deleting it.
8. Update the specification index.

Do not overwrite the original specifications until their replacements have been validated.

# PHASE 7 — Validation

Perform a comprehensive validation.

Verify:

- No original requirements are missing.
- No requirements are duplicated unintentionally.
- No conflicting specifications exist.
- Dependencies are accurate.
- All existing implementation work is preserved.
- Task statuses are accurate.
- Documentation links work.
- Spec Kit commands and workflows remain compatible.
- The new specifications can be maintained independently.

# STRICT CONSTRAINTS

1. Do not rebuild the application.
2. Do not regenerate completed code.
3. Do not introduce new features.
4. Do not change the technology stack.
5. Do not modify database schemas or migrations.
6. Do not change application behavior.
7. Do not mark incomplete work as completed.
8. Do not discard historical decisions.
9. Do not invent requirements to fill documentation gaps.
10. Do not execute implementation tasks during this exercise.

# EXECUTION STRATEGY

Work in two stages.

STAGE A — AUDIT AND PROPOSAL

- Inspect everything.
- Identify feature boundaries.
- Propose the new directory structure.
- Produce the dependency map.
- Produce the requirement traceability matrix.
- Report potential migration risks.
- Wait for explicit approval.

STAGE B — APPROVED MIGRATION

- Execute the approved restructuring.
- Preserve original documentation.
- Validate the new structure.
- Produce a final migration report.

Do not proceed to Stage B without approval.

## Final Deliverables

1. Existing project audit.
2. Proposed modular architecture.
3. New specification directory structure.
4. Requirement traceability matrix.
5. Feature dependency map.
6. Completed implementation mapping.
7. Missing or conflicting requirements report.
8. Migration validation report.

Success means the entire project has a maintainable, modular Spec Kit structure without losing existing implementation or requirements.
