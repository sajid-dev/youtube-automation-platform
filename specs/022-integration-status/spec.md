# Feature Specification: Credentials and Authentication Management

**Feature ID**: 022 · **Status**: Specified, not clarified or planned · **Depends on**: 002, 015

**Source**: section 4 of [new_enhancements.md](../../docs/enhancements/new_enhancements.md), bullets copied as written. Section 14 of that file applies to every enhancement. User stories and acceptance criteria are not written yet.

## What exists today

A daily check covers Drive and each channel's authorization, and the Operations page shows service health. There is no per-provider status page or test button.

## Requirements

Create a dedicated UI page to verify all configured credentials and integrations.

Display the authentication status of every connected provider, including:

- **FR-2201**: Whether credentials are configured correctly.
- **FR-2202**: Whether authentication is successful.
- **FR-2203**: Whether an integration has expired or failed.
- **FR-2204**: Whether additional configuration or authorization is required.

Additional requirements:

- **FR-2205**: Provide an option to test each integration individually.
- **FR-2206**: Display clear success and failure messages.
- **FR-2207**: Provide guidance for resolving authentication errors.

## To clarify before planning

- Constitution III: the page may test credentials but never accept or show them.
- A test of a paid provider must be free or go through the budget.
