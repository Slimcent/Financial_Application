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

## Interfaces

`Data/Interfaces` holds the repository and unit of work contracts; `Data/Implementations` holds their SQLAlchemy implementations. `Services/Interfaces` holds the service contracts (`IUserService`, `IStaffService`, `ICustomerService`, `IAccountTypeService`, `IAccountService`, `ITransactionService`); `Services/Implementations` holds the services that implement them. Interfaces carry the `I` prefix, implementations the same name without it.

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

- **One user type, one role.** `Users.UserTypeId` is required. The role of a user moved from `Users.RoleId` to `UserRoles`, where `UserId` is unique. The database allows at most one role per user; the user service creates the user and its role in the same save, so every user it creates has exactly one.
- **User types and roles are different.** A user type is the kind of user (customer or staff); a role is what the user may do (customer, staff, admin, super admin). The roles a user type allows are in `AppConstants.UserTypeRoleIds` and are checked by the requests that create users (pydantic) and again by the user service (e.g. when a role is changed).
- **Staff and customer records match the user type.** `Staff.UserTypeId` and `Customers.UserTypeId` are fixed by check constraints and, with `UserId`, reference `Users (Id, UserTypeId)` — the same technique as `Transactions (AccountId, UserId)`. The database therefore refuses a staff record for a customer-type user and the reverse, and a user is never both.
- **Claims.** A claim has a type and a value (an endpoint). A user has the claims of its role (`RoleClaims`) and the claims given to it (`UserClaims`). Deleting a user deletes its claims and its role first, since the foreign keys restrict deletes.

## Lookup Seeding

The services refer to lookup rows by the identifiers in `AppConstants`, so the seed inserts exactly those identifiers. At start-up the application checks that every required lookup row exists (one count per table) and adds only the missing ones — all of them on the first run, none on later runs. Existing rows are never changed. Lookup data that contradicts the constants (a required name held by another identifier) stops the start-up with a `LookupSeedError` that lists the rows to correct, instead of being ignored.

The user types (Customer, Staff) are seeded like the other lookups, and the roles include Admin and SuperAdmin, so that staff members can be created with them.

## Password Hashing

Passwords are hashed with bcrypt, which is slow on purpose. The cost is configurable (`BCRYPT_ROUNDS`, default 12); tests use the lowest cost. Hashing runs in a worker thread, so a hash does not block the other requests on the event loop.
