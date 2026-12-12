# Feature Specification: Vector Database and Duplicate Story Prevention

**Feature ID**: 021 · **Status**: Specified, not clarified or planned · **Depends on**: 003, 008, 012

**Source**: section 3 of [new_enhancements.md](../../docs/enhancements/new_enhancements.md), bullets copied as written. Section 14 of that file applies to every enhancement. User stories and acceptance criteria are not written yet.

## What exists today

Topics are already checked for duplicates by wording (pg_trgm) and meaning (pgvector, 003). Stories themselves (plot, characters) are not compared.

## Requirements

- **FR-2101**: Integrate our existing vector database throughout the platform.
- **FR-2102**: Use the vector database to identify and prevent duplicate or highly similar stories from being generated.
- **FR-2103**: Before generating a new story, compare it against previously generated and stored stories.
- **FR-2104**: Detect duplicate plots, storylines, characters, and substantially similar story content.
- **FR-2105**: Store previously generated stories and their relevant metadata in the vector database.
- **FR-2106**: Use similarity searches to avoid generating repetitive content.
- **FR-2107**: Ensure the system maintains story uniqueness while allowing users to generate multiple stories within the same niche or theme.

**Important:** The goal is to prevent duplicate story generation, not to prevent users from creating multiple stories within the same niche.

## To clarify before planning

- Is the check per channel or across all channels? Constitution IV isolates channel data.
- What similarity level counts as duplicate?
