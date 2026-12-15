# Documentation

Project documentation for Financial Application.

- [Architecture](architecture.md) — Project structure and component responsibilities.
- [Design Decisions](decisions.md) — Architecture, entity mappings and database decisions.
- [Change Log](development/changeLog.md) — Development changes and test results.
- [Generic Repository and Unit of Work](development/002-generic-repository.md) — Data access layer added on 2026-11-13.
- [Service Layer](development/003-service-layer.md) — Services on the generic repository and unit of work, added on 2026-11-15.
- [Unit of Work Transactions](development/004-unit-of-work-transactions.md) — Transactions for changes to several tables, added on 2026-11-28.
- [User Types, Roles and Claims](development/005-user-types-roles-and-claims.md) — User types, user roles and claims, added on 2026-11-28.
- [Lookup Codes and Role User Types](development/006-lookup-codes-and-role-user-types.md) — Lookup codes, roles that belong to user types, active roles and relationship naming, added on 2026-12-06.
- [Role and Claim Service](development/007-role-and-claim-service.md) — The role and claim service, the database rule for a user's role, protected seeded rows and file naming, added on 2026-12-07.
- [User Creation Through Navigations](development/008-user-creation-through-navigations.md) — Users created with their record, role and claims in one add and one save; roles always replaced, never removed; claim activation, added on 2026-12-08.
- [Role Locks, Active Roles and Customer Roles](development/009-role-locks-active-roles-and-customer-roles.md) — Row locks for role changes, deactivating only unused roles, moving the users of a role, the customer's role from the request, one user per customer creation, added on 2026-12-09.
