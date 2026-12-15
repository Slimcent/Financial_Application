# Design Decisions

## Project Structure

The project follows a layered structure, separating application logic, services, models and database access.

Existing application and processing classes remain in place. Services, repositories, models and utilities have been moved into their respective packages, with imports updated accordingly.

The previous data access code — the raw SQL connection pool (`Data/database_connection.py`), the SQL query files (`Data/SqlQueries`) and the account and transaction repositories — has been removed. All database access goes through the generic repository and the unit of work.

## SQLAlchemy

SQLAlchemy 2.x typed mappings are used for entity definitions.

Relationships, foreign keys and shared column types are defined explicitly to keep database mappings consistent.

## Entity Identifiers

UUID identifiers are used for major entities. Integer identifiers are retained for smaller lookup tables where suitable.

## Audit Fields

Common entity properties are defined in the base entity. Audit fields include creation and modification timestamps, with nullable references for the users responsible for those operations.

## Migrations

Alembic configuration and migration files are maintained under `Data/Migrations`.

Revision `79366144bc84` replaces the previous migration history and serves as the initial schema for new databases.

Existing databases using older revisions require separate handling. The new baseline is not intended as an automatic upgrade path.

Schema changes after the baseline are new revisions on top of it, never edits of an applied revision. Revision `87878a138824` adds `Accounts.Active` (existing accounts stay active). The migration tests check that the schema after `alembic upgrade head` is exactly the schema of the entities.

Revision `faf8d4a5ab24` adds the user types, user roles and claims. It moves existing data instead of dropping it: every user gets the user type of its staff or customer record (or of its role), every user's `RoleId` is copied to `UserRoles` before the column is dropped, and the downgrade copies the roles back. It inserts the two user types itself, because the existing users need them before the application's seeding runs, and it stops before changing anything if a user has both a staff and a customer record. Its data statements are tested by running them on SQLite.

Revision `8d2f6b1c4e90` adds `UserRoles.UserTypeId` (filled in from the users) and the foreign keys `UserRoles (UserId, UserTypeId)` → `Users (Id, UserTypeId)` and `UserRoles (RoleId, UserTypeId)` → `Roles (Id, UserTypeId)`, with the unique key `Roles (Id, UserTypeId)`; the index of `UserRoles.RoleId` becomes an index on `(RoleId, UserTypeId)`, created before the old one is dropped (MySQL keeps an index for every foreign key). It stops before changing anything if a user has a role of another user type.

Revision `3c9e1a7d5b42` adds `Code` to every lookup table, `Roles.UserTypeId` and `Roles.Active`. Existing rows get the code of the seed for their identifier, any other row `<TABLE PREFIX>_<Id>` (e.g. `ACCOUNT_TYPE_5`); existing roles get the user type the code used to give them (`AppConstants.UserTypeRoleIds`), a role added later the user type of the users who have it. It stops before changing anything if a user has a role that would belong to another user type. The migration tests compare each revision with the entities as they were at that revision (the entity schema with the later revisions' downgrades applied).

## Interfaces

`Data/Interfaces` holds the repository and unit of work contracts; `Data/Implementations` holds their SQLAlchemy implementations. `Services/Interfaces` holds the service contracts (`IRoleAndClaimService`, `IUserService`, `IStaffService`, `ICustomerService`, `IAccountTypeService`, `IAccountService`, `ITransactionService`); `Services/Implementations` holds the services that implement them. Interfaces carry the `I` prefix, implementations the same name without it.

## Generic Repository

A single generic repository, `Repository[TEntity]`, is used for every entity instead of separate data access code per entity, so database access has one consistent implementation. Every service uses it.

- **Naming.** Operations are grouped into add, update, delete, get and save, with `_single` and `_range` forms. Only methods ending in `_async` are awaited.
- **Staged and persisted operations.** An operation without the suffix only stages a change; an `_async` operation writes its own data at once, in its own transaction.
- **Queries.** Filters are SQLAlchemy expressions. Related objects are loaded explicitly with includes, because relationships never load implicitly (`raise_on_sql`).
- **`get_single_async`** requires a filter and fails when more than one row matches, instead of returning the first row.
- **Aggregates.** `count_async`, `sum_async` and `exists_async` accept criteria or a statement built from `query()`, so they can work across joins.
- **Bulk operations** load the matching rows and change them through the ORM, so entity events and defaults apply. Rows are processed in batches (500 by default) to limit memory use.
- **Row locks.** A `for_update` read refreshes an entity already in memory with the locked values and keeps its staged changes.

## Unit of Work

`UnitOfWork` (contract `IUnitOfWork`, named like its folder) owns one session for a business operation and gives access to the repositories of every entity.

- Staged changes are written only by `save_changes_async()`, in one transaction and in the order the operations were called.
- `_async` operations run on the unit of work's own session. Staged changes are set aside while they run, so only the operation's data is committed and it never waits on row locks held by the unit of work.
- After a rollback or a failed save, entities keep the values they were loaded with and can still be read.
- When the `async with` block ends, the session is closed (or invalidated if closing fails), and the repositories of that unit of work stop working.

## Unit of Work Transactions

Changes to two or more tables that must be persisted together can run in a transaction of the unit of work: `begin_transaction_async()`, `commit_transaction_async()`, `rollback_transaction_async()`.

- **Inside the unit of work.** The transaction belongs to the unit of work, not to a separate transaction manager; it is scoped like the unit of work.
- **One session.** While a transaction is open, the unit of work and its repositories work on the same session through a view of it whose `commit()` only writes (flushes) into the open database transaction. `save_changes_async()` and the repository's `_async` operations are unchanged: outside a transaction they commit at once as before, inside one their writes wait for `commit_transaction_async()`.
- **All or nothing.** No savepoints and no nested transactions: a failure inside the transaction rolls all of it back, and the transaction can then only end without committing. A transaction that is not committed when the `async with` block ends is rolled back.
- **Entities after a rollback.** Entities get the values they had before the transaction changed them; entities added in the transaction (also through `_async` operations) become new again; entities deleted in it are tracked again.

## Service Layer

Services contain the business rules and use only the unit of work they are given; they hold no session and no state, so one instance of each serves every caller.

- **Unit of work from the caller.** Every operation takes an active unit of work as its first argument. The caller creates it (from the container's factory), enters it and passes it on, like a request-scoped dependency of an API.
- **One save per operation.** An operation that changes data stages its changes and calls `save_changes_async()` once, so everything it changes is saved in one transaction. The `_async` write operations of the repository are not used by services: they commit at once and would release row locks.
- **Composition.** Services that build on each other share the caller's unit of work: the staff and customer services use the `stage_*` and `ensure_*` operations of the user service, which check and stage but do not save.
- **Locking.** Funding and transfers read the accounts with `for_update`; a transfer locks both accounts in one query ordered by primary key, so concurrent transfers cannot deadlock each other.

## Dependency Injection

`Infrastructure/DependencyInjection/container.py` is the single composition root: it creates the database and the services and hands out units of work. Application classes receive the unit of work factory and the service interfaces through their constructors; nothing creates its own database connection.

## Error Handling

Services raise domain errors (`Services/Exceptions`) instead of returning `None` or `False`.

- Only a unique key violation is a conflict. A foreign key violation is a restricted delete (when deleting) or a missing record; a check constraint violation is a business rule; any other refusal is a `PersistenceError`. A value the database cannot store is an `InvalidInputError`.
- The kind of violation is read from each database's own signal (MySQL error number, PostgreSQL SQLSTATE, SQLite message), and the constraint name from the error, so particular constraints can have their own message (for example an email address in use).
- A generated account number taken by another operation between the check and the save is retried with a new number (up to three saves).
- Error messages describe the problem without personal or account data: no email addresses, no account numbers.

## Responses

Responses are pydantic models with a shared base (`BaseResponse`) that rejects unknown fields.

- Identifiers have exactly the type of their key column: `GuidId` (a UUID; from JSON, its text form) and `IntegerId` (an int; not a bool, float or text).
- Money fields are `Decimal`, as the entities store money. They also accept floats, taken by their shortest text form, so a float gains no binary rounding digits.
- Accounts show whether they are active (`AccountsResponse.active`); account responses show whether their holder is (`AccountResponse.active`).

## Account Deactivation and Closing

Customers with accounts or transactions cannot be deleted. Instead, deactivating a customer deactivates the customer's user and every account (in one transaction); balances and history are kept. Inactive accounts cannot be funded, send or receive transfers, and a deactivated customer cannot open accounts. An account with a zero balance and no transactions can be closed (deleted); a customer whose accounts are all closed can be deleted.

## User Types, Roles and Claims

The tables for authentication and authorisation follow the existing patterns: integer keys for the lookup table `UserTypes`, GUID keys for `UserRoles`, `UserClaims` and `RoleClaims`, an `Active` flag, and foreign keys that restrict deletes.

- **One user type, one role.** `Users.UserTypeId` is required. The role of a user moved from `Users.RoleId` to `UserRoles`, where `UserId` is unique. The database allows at most one role per user; the user service creates the user and its role in the same save, so every user it creates has exactly one, and a role is only ever replaced (`change_user_role` with the new role), never taken away.
- **Users are created through their navigations.** `UserService.stage_new_user()` is the single way to create a user. The user type decides the record a user needs (`Staff` / `Customer`, or none); the record, the role (`User.user_role`), the claims (`User.claims`) and - for a customer - the first account (`User.accounts`) are attached to the new user, and only the user is staged: SQLAlchemy writes everything reachable from it, fills in the foreign keys, and the caller's one save is all or nothing. No explicit unit of work transaction is needed for that (one save is one transaction); the operations still join a transaction the caller began. The database cannot require a user to have a record (a foreign key points the other way), so the user service enforces it.
- **User types and roles are different.** A user type is the kind of user (customer or staff); a role is what the user may do (customer, staff, admin, super admin, and any role added later). Every role belongs to one user type (`Roles.UserTypeId`), and a user can only have a role of its own user type. This is data, not code: the list that used to be fixed in `AppConstants.UserTypeRoleIds` (and checked by the requests) is gone, so roles created later can be given to users. The services check it (for clear errors) and the database enforces it: `UserRoles.UserTypeId`, with `UserId` and `RoleId`, references `Users (Id, UserTypeId)` and `Roles (Id, UserTypeId)` — the same technique as `Staff` and `Customers` — so a user and its role always share the user type, and neither a user's user type nor a role's user type can change while the role is given to the user.
- **One service for roles and claims.** `RoleAndClaimService` owns roles, the role of each user and claims. Other services use it through dependency injection: the user service asks it for the role and the claims of a new user (`stage_user_in_role`, `stage_user_claims`, which attach them to the user's navigations). The user service no longer changes roles (`change_user_role` lives in the role and claim service only).
- **Seeded rows belong to the application.** The rows of the lookup seed are recognised by their codes (`lookup_seed.seeded_codes` / `is_seeded`). Seeded roles and account types cannot be deleted (the seed would add them again, and the services refer to them through `AppConstants`); seeded roles cannot be deactivated either. They can be renamed.
- **Claims are normalised.** Claim types are lower case; an endpoint claim is `"<METHOD> <path>"` with the method in upper case and the path in lower case without a trailing `/`; any other value is lower case with single spaces. MySQL compares text without regard to case and SQLite does not: storing one canonical form makes a claim unique on both, and lets authorisation compare an endpoint with the same function later. Role names are compared without regard to case by the service for the same reason.
- **Batches are all or nothing.** Creating, renaming or deleting several roles, and adding, activating or deactivating several claims, is one save: every item is checked first, and either all are written or none. Renaming several roles refuses a name that another role has, even one renamed in the same call (names cannot be swapped in one call, so the unique key can never fail half-way).
- **The services set the user types they create; roles come from the request.** A staff member is always of the staff user type and a customer of the customer user type, so the services set those. The role is never fixed in the code: `StaffCreateRequest.role_id` and `CustomerCreateRequest.role_id` select an active role of the user type, checked by the role and claim service (roles added later, e.g. a premium customer role, can be chosen).
- **A user always has an active role.** A role is only replaced, never taken away (`change_user_role`, `move_users_to_role`), only an active role is given, and a role can only be deactivated when nobody has it (its users are moved to another role first). Seeded roles are never deactivated.
- **Concurrent role changes are serialised with row locks.** `change_user_role` reads the new role and then the user's `UserRoles` row with `for_update`; the unit of work's database transaction (from its first read to its save, or the caller's transaction) holds the locks, so a second change of the same user waits and then finds the role the first one gave (and is refused if it expected the old one). `move_users_to_role` locks both roles (in Id order), `add_user_to_role` and `toggle_role_active_status` the role. Roles are always locked before `UserRoles` rows, so the role operations cannot deadlock each other. User creation does not lock the role (it would make every customer creation wait for the previous one, the password hashing included): a role deactivated at the very moment a user is created with it can still be given; the deactivation check covers every other case.
- **What the database cannot enforce.** That a user has a staff or customer record, and that it has a role, can only be checked once all the rows of the new user exist. MySQL has no deferrable constraints, its triggers run row by row, and check constraints cannot read other tables; a circular foreign key from `Users` would need the rows in an impossible order. The user service enforces both (`stage_new_user`), and the database enforces what it can: the record and the role belong to the user's user type (composite foreign keys), and a user has at most one of each (unique keys).
- **Staff and customer records match the user type.** `Staff.UserTypeId` and `Customers.UserTypeId` are fixed by check constraints and, with `UserId`, reference `Users (Id, UserTypeId)` — the same technique as `Transactions (AccountId, UserId)`. The database therefore refuses a staff record for a customer-type user and the reverse, and a user is never both.
- **Claims.** A claim has a type and a value (an endpoint). A user has the claims of its role (`RoleClaims`) and the claims given to it (`UserClaims`). Deleting a user deletes its claims and its role first, since the foreign keys restrict deletes.

## Lookup Seeding

The services refer to lookup rows by the identifiers in `AppConstants`, so the seed inserts exactly those identifiers. Every lookup row also has a `Code`, a unique and stable identifier given when the row is created and never changed (it is in the requests that create a row, never in those that edit one). The seed recognises its rows by identifier and code, not by name: names are for people and can be changed, so renaming a seeded row (e.g. "Admin" to "Administrator") neither warns nor stops the seeding.

At start-up the application checks that every required lookup row exists with its identifier and code (one count per table) and adds only the missing ones — all of them on the first run, none on later runs. Existing rows are never changed. Lookup data that contradicts the seed — a required identifier held by a row with another code, a required code held by another identifier, or the name of a missing row taken by another row — stops the start-up with a `LookupSeedError` that lists the rows to correct, instead of being ignored.

The user types (Customer, Staff) are seeded before the roles, which belong to them; the roles include Admin and SuperAdmin, so that staff members can be created with them.

## Naming

- **Files.** Every module file is snake_case (PEP 8): `Models/Entities/role.py`, `Services/Implementations/user_service.py`, `Models/Dtos/Request/staff_create_request.py`, `Infrastructure/security.py`, and the tests after them (`test_user_service.py`). Entity modules are named after their entity in the singular (`account.py`, `role.py`). Packages (directories) keep their PascalCase names.
- **Classes.** PascalCase. Requests are named `<Entity><Action>Request` — `UserCreateRequest`, `UserUpdateRequest`, `CustomerCreateRequest`, `StaffCreateRequest`, `RoleCreateRequest`, ...; application classes `<Entity>Application` (`AccountTypeApplication`).
- **Mapped attributes.** Columns are named in PascalCase, as in the database; relationships in snake_case (`user`, `user_type`, `staff`, `customer`, `account_type`, ...), so include paths look alike for every entity. A test checks every relationship name.

## Password Hashing

Passwords are hashed with bcrypt, which is slow on purpose. The cost is configurable (`BCRYPT_ROUNDS`, default 12); tests use the lowest cost. Hashing runs in a worker thread, so a hash does not block the other requests on the event loop.
