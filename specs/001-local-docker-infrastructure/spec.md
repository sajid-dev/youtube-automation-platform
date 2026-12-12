# Feature Specification: Local Docker infrastructure

**Feature ID**: 001 · **Original IDs**: F15, US1 · **Status**: 7 of 8 tasks checked, 1 open

**Original documents**: [spec](../archive/001-youtube-automation-pipeline/spec.md), [plan](../archive/001-youtube-automation-pipeline/plan.md), [tasks](../archive/001-youtube-automation-pipeline/tasks.md) · **Index**: [specs/README.md](../README.md)

## User Scenarios & Testing

### User Story 1 - Install and run the system locally (Priority: P1)

The Operator installs the system on their own computer by following the documentation, provides
provider accounts and credentials once, and gets all services running and healthy. If the
computer restarts, the system comes back on its own with no lost data.

**Why this priority**: nothing else works without a running, recoverable installation.

**Independent Test**: on a clean machine, follow the installation guide, start the system, confirm
every service reports healthy, restart the machine, and confirm it returns to healthy with the
same data.

**Acceptance Scenarios**:

1. **Given** a clean computer with the prerequisites from the guide, **When** the Operator follows
   the installation steps, **Then** all services start and report healthy without undocumented
   steps.
2. **Given** a running system with production data, **When** the computer restarts, **Then** all
   services return to healthy automatically and all prior data is intact.
3. **Given** a database backup, **When** the Operator follows the restore procedure on an empty
   installation, **Then** the system state matches the backup.

---

## Requirements

#### F15. Local Docker deployment

**Purpose**: run everything reliably on one local computer.

**Inputs**: installation guide; environment configuration; credentials.
**Outputs**: running services (orchestrator, database, renderer, web application, and Redis only
if queue mode is adopted); backups; logs.

**Functional requirements**

- **FR-1501**: The system MUST run with Docker Compose on one computer.
- **FR-1502**: Every service MUST have persistent storage for its state, a health check, and an
  automatic restart policy.
- **FR-1503**: Configuration MUST come from environment settings; an example file MUST list every
  setting with placeholder values.
- **FR-1504**: Credentials MUST be stored securely and never appear in files committed to the
  repository, logs, or Drive.
- **FR-1505**: The database and renderer MUST be reachable only from inside the system; the
  orchestration interface and the web application MUST be reachable only from the local computer
  and require login.
- **FR-1506**: System MUST take a daily database backup, keep at least 7, and document how to
  restore.
- **FR-1507**: Logs MUST be size-limited and rotated; resource limits MUST be set (at least for the
  renderer).
- **FR-1508**: The repository MUST contain installation, startup, shutdown, backup, restore, channel
  onboarding, credential rotation, and failure recovery guides.

**Business rules**

- **BR-1501**: Use the simplest setup that meets the requirements; no extra services without a
  documented reason.

**Failure scenarios**: service unhealthy (restart automatically, notify if it keeps failing);
disk full (stop production, notify); backup fails (notify).

**Acceptance criteria**

- **AC-1501**: Following the guide on a clean machine reaches a healthy system without undocumented
  steps.
- **AC-1502**: A restore test from backup succeeds before first production use.
