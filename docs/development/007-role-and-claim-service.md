# 007 — Role and Claim Service

## Summary

Added the role and claim service (`IRoleAndClaimService` / `RoleAndClaimService`): roles, the role of each user, and the claims of users and roles. Before that, three issues were fixed: the database now enforces that a user's role belongs to the user's user type, the seeded roles and account types cannot be deleted, and every module file follows one naming convention (snake_case), with request classes named `<Entity><Action>Request`.

No API endpoints were added. The service has no tests of its own yet: they will be written with the rework of the user service.

## Naming

- Every module file is snake_case (PEP 8); classes keep their PascalCase names. Renamed, with their tests and every import:
  - `Application/*` (`account_application.py`, `account_type_application.py`, `customer_application.py`, `staff_application.py`, `transaction_application.py`), `ApplicationProcessing/*` (`process_account.py`, `process_transaction.py`);
  - `Models/Entities/Roles.py`, `Staff.py`, `accounts.py` → `role.py`, `staff.py`, `account.py`;
  - `Models/Dtos/Request/*` and `Models/Dtos/Response/*` (e.g. `StaffCreateRequest.py` → `staff_create_request.py`, `UserResponse.py` → `user_response.py`);
  - `Services/Implementations/*` (e.g. `UserService.py` → `user_service.py`; also `AuthenticationService.py` → `authentication_service.py`), `Services/Handler/AccountNumber.py` → `account_number.py`;
  - `Models/Constants/AppConstants.py` → `app_constants.py`, `AppConstantDependency.py` → `app_constant_dependency.py`, `Infrastructure/Security.py` → `security.py`.
- Classes: `UpdateUserRequest` → `UserUpdateRequest`, `UserRequest` → `UserCreateRequest`, `CustomerRequest` → `CustomerCreateRequest`, `AccountTypesApplication` → `AccountTypeApplication`.
- The unused modules (`authentication_service.py`, `app_constant_dependency.py`, `Data/database_connection.py`, `Data/Implementations/transaction_repository.py`) only had their imports updated to the new module names (`app_constant_dependency.py` now imports the `AppConstants` class, not the module); their code is unchanged.

## The Role of a User in the Database

A user can only have a role of its own user type. Besides the service check, the database enforces it (revision `8d2f6b1c4e90`):

| Table | Change |
| --- | --- |
| `UserRoles` | `UserTypeId` INTEGER, required: the user type of both the user and the role; foreign keys `(UserId, UserTypeId)` → `Users (Id, UserTypeId)` and `(RoleId, UserTypeId)` → `Roles (Id, UserTypeId)`; indexes `(UserId, UserTypeId)` and `(RoleId, UserTypeId)` (the latter replaces the index on `RoleId`) |
| `Roles` | Unique key `(Id, UserTypeId)` |

The migration fills `UserRoles.UserTypeId` in from the users and stops before changing anything if a user has a role of another user type. While a user has a role, neither the user's user type nor the role's user type can change. `UserService` sets `UserTypeId` when it creates a user's role (its only change).

## Seeded Rows

`Data/Seed/lookup_seed.py` has `seeded_codes(model)` and `is_seeded(row)`: a row is a seeded row when its code is one of the seed's codes. `AccountTypeService.delete_account_type()` refuses a seeded account type (`BusinessRuleError`); the role and claim service refuses deleting (and deactivating) a seeded role. Seeded rows can still be renamed.

## Role and Claim Service

`Services/Interfaces/i_role_and_claim_service.py`, `Services/Implementations/role_and_claim_service.py`; `Container.role_and_claim_service`; `Application/role_and_claim_application.py` (demo workflows, wired in `main.py`).

| Group | Operations |
| --- | --- |
| Roles | `create_role`, `create_roles`, `get_role_by_id`, `get_roles` (filter: active, user type, search in code and name; paged), `update_role`, `update_roles`, `toggle_role_active_status`, `delete_role`, `delete_roles` |
| The role of a user | `get_user_role`, `get_users_in_role` (paged, search in names and email), `add_user_to_role`, `change_user_role`, `remove_user_from_role`; building block `stage_user_in_role` |
| Claims of users | `add_user_claim`, `add_user_claims`, `get_user_claims`, `update_user_claim`, `delete_user_claim`, `get_effective_user_claims` |
| Claims of roles | `add_role_claim`, `add_role_claims`, `get_role_claims`, `update_role_claim`, `delete_role_claim` |

Rules:

- A new role needs an existing, active user type, and a code and a name no other role has (names compared without regard to case). Renaming keeps the code and the user type.
- Several roles (or claims) in one call are one save: all of them or none. Renaming several roles refuses a name another role has, also one renamed in the same call.
- Seeded roles cannot be deleted or deactivated. A role that users have cannot be deleted; a role's claims are deleted with it.
- Only an active role of the user's user type can be given to a user. A user has at most one role: `add_user_to_role` refuses a user that has one (`change_user_role` replaces it, `remove_user_from_role` takes it away).
- `stage_user_in_role(unit_of_work, user, role_id)` checks and stages the role of a user without saving, also for a new user staged in the same unit of work (with its user type set) — for the services that create users, through dependency injection.
- A user's effective claims are the active claims of the user's role (if the role and the user's role are active) and the user's own active claims, each once, with where it comes from (`from_role`, `from_user`).
- Every operation saves once; inside a transaction the caller began, that save writes into the caller's transaction.

Errors: `NotFoundError` (user, role, user type or claim missing), `ConflictError` (code, name, role or claim in use), `DeleteRestrictedError` (role given to users), `BusinessRuleError` (seeded role, inactive role or user type, role of another user type), `InvalidInputError` (invalid role ids).

## Requests and Responses

- Claims are normalised (`normalise_claim_type`, `normalise_claim_value` in `base_request.py`): claim types lower case; an endpoint claim `"<METHOD> <path>"` with the method in upper case and the path in lower case without a trailing `/` (`" get /API/Accounts/ "` → `"GET /api/accounts"`); any other value lower case with single spaces. Applies to `UserClaimRequest`, `RoleClaimRequest` and the new claim requests.
- New requests: `ClaimRequest` (claim type and value: editing a claim, items of the batch requests), `UserClaimsRequest`, `RoleClaimsRequest`, `RolesCreateRequest`, `RolesUpdateRequest` with `RoleUpdateItemRequest`, `RoleFilterRequest` (paged). Batches hold 1 to `MAX_BATCH_SIZE` (100) items without duplicates. `PositiveIds` validates a list of integer keys.
- New response: `ClaimResponse` (a user's effective claim). New mappers in `response_mappers.py`: `to_role_response`, `to_user_role_response`, `to_user_claim_response`, `to_role_claim_response`.

## Testing

- Naming: every test file follows its module's new name; the tests of the renamed classes and fixtures use the new names.
- Database rule: entities (`UserRoles` columns and foreign keys, `Roles` unique key); `tests/unit/Data/Repository/test_user_access_tables.py` (the database refuses a role of another user type, a role change to one, and a change of a role's user type while users have it); revision `8d2f6b1c4e90` (`tests/unit/Data/Migrations/test_8d2f6b1c4e90_enforce_the_role_user_type_of_user_roles.py`).
- Seeded rows: `seeded_codes` / `is_seeded`; seeded account types cannot be deleted (also after a rename).
- Requests and responses: the new models are part of the shared request / response model tests; claim normalisation; the container provides the new service.
- The role and claim service itself has no unit tests yet (see Open Points); every operation was run against SQLite while it was written.
- Verified all 3,632 unit tests locally.

## Open Points

- Unit tests of the role and claim service (with the user service rework).
- `UserService.change_user_role()` duplicates `RoleAndClaimService.change_user_role()`, and `UserService.stage_new_user()` still creates the user's role itself, without checking that the role is active: the user creation rework should use `stage_user_in_role` / `add_user_to_role` through dependency injection.
- `Data/Implementations/transaction_repository.py` (unused) still refers to `User.Staff`.
- Claims can be deleted but not deactivated (`Active` has no operation yet).
- The migrations have not been run against MySQL.
