# Change Log

## 2026-12-09

Details: [009 — Role Locks, Active Roles and Customer Roles](009-role-locks-active-roles-and-customer-roles.md).

### Added

- `RoleAndClaimService.move_users_to_role()` and `RoleUsersMoveRequest`: every user of a role moves to another active role of the same user type, in one save.
- `CustomerCreateRequest.role_id`: the customer's role comes from the request.

### Changed

- `change_user_role` locks the new role and the user's role row until the save, so concurrent changes of a user are made one after the other; `add_user_to_role` and `move_users_to_role` lock the roles they give.
- Only a role that no user has can be deactivated.
- The customer service gives the role of the request (an active role of the customer user type) instead of the seeded customer role.
- A customer creation that retries its save (taken account number) builds the user and hashes its password once.

### Testing

- Tests for the locks, the deactivation rule, moving users, customer roles from the request and the single user build; each fix checked by breaking it on purpose.
- Verified all 3,991 unit tests locally.

## 2026-12-08

Details: [008 — User Creation Through Navigations](008-user-creation-through-navigations.md).

### Added

- `UserRoleChangeRequest`: a user's role is changed to a new role, which is required.
- Claim activation: `toggle_user_claim_active_status`, `toggle_role_claim_active_status`, and `deactivate_*` / `activate_*` for several user or role claims at once (all or nothing).
- `RoleAndClaimService.stage_user_claims()`; optional `claims` in `UserCreateRequest` and `StaffCreateRequest`.
- `USER_CONFLICT_MESSAGES` (email, role and claim conflicts of a new user), shared by the user, staff and customer services.
- Tests of the role and claim service and of its requests; tests of user creation through the navigations.

### Changed

- Users are created through their navigations: `UserService.stage_new_user(request, record)` attaches the staff or customer record the user type requires, the role and the claims (through the role and claim service) and stages only the user; the staff and customer services pass their record (and the customer's first account) and save once.
- Only active roles of the user's user type are given to users, when they are created and when their role changes.
- `RoleAndClaimService.change_user_role()` takes a `UserRoleChangeRequest` (current role and new role).
- `UserService` receives `IRoleAndClaimService` (dependency injection); `create_user` only creates users of user types without a staff or customer record.

### Removed

- `UserService.change_user_role()` (roles belong to the role and claim service).
- `RoleAndClaimService.remove_user_from_role()` (a user is never left without a role).

### Testing

- Verified all 3,938 unit tests locally.

## 2026-12-07

Details: [007 — Role and Claim Service](007-role-and-claim-service.md).

### Added

- Role and claim service (`IRoleAndClaimService` / `RoleAndClaimService`, `Container.role_and_claim_service`, `RoleAndClaimApplication`): creating, renaming, activating / deactivating, deleting and filtering roles (one or several at once); adding users to roles, changing and removing their roles, reading a user's role and the users of a role; adding, editing, deleting and reading claims of users and roles; a user's effective claims; `stage_user_in_role` for the services that create users.
- Requests `ClaimRequest`, `UserClaimsRequest`, `RoleClaimsRequest`, `RolesCreateRequest`, `RolesUpdateRequest` / `RoleUpdateItemRequest`, `RoleFilterRequest`; response `ClaimResponse`; role, user role and claim response mappers.
- `UserRoles.UserTypeId` and the foreign keys to `Users (Id, UserTypeId)` and `Roles (Id, UserTypeId)`: the database refuses a role of another user type (revision `8d2f6b1c4e90`).
- `seeded_codes()` / `is_seeded()` in the lookup seed.

### Changed

- Seeded account types cannot be deleted; seeded roles cannot be deleted or deactivated.
- Claim types and values are normalised to one canonical form by the requests.
- Module files are snake_case everywhere (e.g. `user_service.py`, `staff.py`, `staff_create_request.py`, `security.py`); `UpdateUserRequest`, `UserRequest`, `CustomerRequest` and `AccountTypesApplication` are now `UserUpdateRequest`, `UserCreateRequest`, `CustomerCreateRequest` and `AccountTypeApplication`.

### Testing

- Tests for the database rule of a user's role, revision `8d2f6b1c4e90`, the protected seeded rows and claim normalisation; test files renamed after their modules. No tests of the role and claim service yet.
- Verified all 3,632 unit tests locally.

## 2026-12-06

Details: [006 — Lookup Codes and Role User Types](006-lookup-codes-and-role-user-types.md).

### Added

- `Code` on every lookup table (`UserTypes`, `Roles`, `AccountTypes`, `TransactionTypes`, `TransactionModes`, `TransactionStatuses`): a unique, stable identifier given when a row is created and never changed.
- `Roles.UserTypeId` (every role belongs to one user type) and `Roles.Active`; revision `3c9e1a7d5b42`.
- Requests `RoleCreateRequest` / `RoleUpdateRequest`, `UserTypeCreateRequest` / `UserTypeUpdateRequest`, `AccountTypeCreateRequest` / `AccountTypeUpdateRequest`; `code` in the role, user type and account type responses.

### Changed

- The roles a user can have come from the database (`Roles.UserTypeId`) instead of `AppConstants.UserTypeRoleIds`: roles added later can be given to users of their user type.
- The staff service sets the staff user type, the customer service the customer user type and role; `StaffCreateRequest` and `CustomerRequest` no longer carry them.
- Lookup seeding recognises its rows by identifier and code instead of name; seeded rows can be renamed.
- Account types are created with a code (`AccountTypeService.add_account_type`); renaming keeps it.
- `Staff.User` / `User.Staff` renamed to `Staff.user` / `User.staff`: every relationship is snake_case.

### Removed

- `AppConstants.UserTypeRoleIds`, `check_role_for_user_type`, `RoleRequest`, `UserTypeRequest`, `AccountTypeRequest`.

### Testing

- Added tests for the new columns, requests, seeding and revision `3c9e1a7d5b42`; migration tests compare each revision with the entities as they were at that revision.
- Verified all 3,547 unit tests locally.

## 2026-11-28

Details: [004 — Unit of Work Transactions](004-unit-of-work-transactions.md), [005 — User Types, Roles and Claims](005-user-types-roles-and-claims.md).

### Added

- Transactions in the unit of work: `begin_transaction_async()`, `commit_transaction_async()` and `rollback_transaction_async()`, for changes to two or more tables saved together.
- Tables `UserTypes`, `UserRoles`, `UserClaims` and `RoleClaims` (entities, unit of work repositories, revision `faf8d4a5ab24`).
- `Users.UserTypeId`, `Staff.UserTypeId` and `Customers.UserTypeId`: every user belongs to one user type; staff and customer records belong to users of their user type.
- Seeding of the user types (Customer, Staff) and of the Admin and SuperAdmin roles; `AppConstants` user type and role identifiers and the roles of each user type.
- `user_type_id` and `role_id` in `UserRequest`, `StaffCreateRequest` and `CustomerRequest`; `user_type_id` and `user_type` in `UserResponse`.
- Requests `UserTypeRequest`, `UserRoleRequest`, `UserClaimRequest`, `RoleClaimRequest` and responses `UserTypeResponse`, `UserRoleResponse`, `UserClaimResponse`, `RoleClaimResponse`.
- `IUserService.change_user_role()` and `IUserService.stage_user_deletion()`; deleting a user, staff member or customer deletes the user's role and claims.
- Tests for transactions, the new tables and their migration, the requests and responses, and the user, staff and customer services.

### Removed

- `Users.RoleId` (with its index and foreign key) and the `User.Role` / `Role.Users` relationships.
- The "also a staff member" / "also a customer" delete checks of the customer and staff services.
- `Data/SqlQueries/user_sql_queries.py`, `staff_sql_queries.py`, `customer_sql_queries.py` and `Data/Implementations/account_repository.py` (raw SQL that read `Users.RoleId`).

## 2026-11-15

Details: [003 — Service Layer](003-service-layer.md).

### Services

- Moved every service to the generic repository and the unit of work; the caller passes the unit of work into every call.
- Added service interfaces (`Services/Interfaces`) and a composition root (`Infrastructure/DependencyInjection`).
- Added domain errors (`Services/Exceptions`); services raise them instead of returning `None` or `False`.
- Database refusals are translated by kind: only unique violations are conflicts. Error messages no longer contain email addresses or account numbers.
- Funding and transfers lock the accounts, check that accounts and owners are active, and record transfers with a shared reference. Filtering and paging run in the database.
- Added closing accounts and deactivating customers (user and accounts); a deactivated customer cannot open accounts.
- Password hashing cost is configurable (`BCRYPT_ROUNDS`) and hashing runs off the event loop.

### Data Access

- Removed the raw SQL connection pool, the SQL query files and the account and transaction repositories.
- Renamed `IUnitofWork` / `UnitofWork` to `IUnitOfWork` / `UnitOfWork`; added `UnitOfWorkFactory`.
- `sum_async` accepts a statement built from `query()`.

### Database

- Added `Accounts.Active` (revision `87878a138824`).
- Added lookup seeding (`Data/Seed`): missing rows are added at start-up; contradicting lookup data is reported.
- Corrected `AppConstants.WithdrawalTransactionTypeId` (3).

### Models

- Converted the response models to pydantic (`BaseResponse`): strict identifiers, `Decimal` money (floats accepted), `active` on accounts and account holders.
- Added an optional description to `FundAccountRequest`.

### Application

- Application and processing classes receive the unit of work factory and the services through their constructors.

### Testing

- Added response, service, error handling, mapping, seeding, password hashing and composition root tests, and tests for revision `87878a138824`.
- Adapted the migration tests to the revision chain and the entity tests to `Accounts.Active`.
- Added `aiosqlite` to `requirements.txt`.
- Verified all 2,663 unit tests locally with SQLAlchemy 2.1.

## 2026-11-13

Details: [002 — Generic Repository and Unit of Work](002-generic-repository.md).

### Data Access

- Added the generic repository (`IRepository`, `Repository`) and the unit of work (`IUnitofWork`, `UnitofWork`).
- Staged operations are persisted together by the unit of work; `_async` operations persist at once.
- Bulk updates and deletes go through the ORM and run in batches.
- The unit of work closes its session when its block ends.

### Testing

- Added `pytest-asyncio` and set `asyncio_default_fixture_loop_scope` in `pytest.ini`.
- Added 309 repository and unit of work tests, run on SQLite in memory.
- Fixed an issue found by the tests where new related objects could be left unsaved.
- Verified all 1,626 unit tests locally.

## 2026-11-12

### Project Structure

- Reorganised models, services, repositories and utilities into separate packages.
- Updated imports across the existing application and processing classes.
- Added directories for API components, service interfaces and repository interfaces.
- Separated unit and integration tests.

### Database

- Updated entity mappings to SQLAlchemy 2.x conventions.
- Added UUID identifiers for major entities.
- Updated relationships, foreign key constraints and shared audit fields.
- Moved database connections and SQL queries into `Data`.
- Replaced the previous migration history with initial revision `79366144bc84`.

### Testing

- Added unit tests for entity mappings, relationships, column types and migrations.
- Retained and relocated the existing request validation tests.
- Verified all 1,317 unit tests locally.
- Confirmed application, processing and service module imports.
- Verified the Alembic migration head.

Database migrations and end-to-end workflows have not yet been tested against a fresh database.