# Architecture

Financial Application is a Python banking application organised into separate layers for application logic, business services, data access and shared models.

## Project Structure

```text
Api/
├── Dependencies/
└── Router/

Application/
ApplicationProcessing/

Models/
├── Constants/
├── Dtos/
│   ├── Request/
│   └── Response/
├── Entities/
├── Enums/
└── Pagination/

Data/
├── Extensions/
├── Implementations/
├── Interfaces/
├── Migrations/
├── MockData/
└── Seed/

Services/
├── Exceptions/
├── Extensions/
├── Handler/
├── Implementations/
└── Interfaces/

Infrastructure/
├── DependencyInjection/
├── Logging/
└── security.py

tests/
├── unit/
└── integration/

docs/
```

## Application Layers

**Application** contains the account, account type, customer, role and claim, staff and transaction application classes. `ApplicationProcessing` handles supporting processing operations. Both receive their dependencies through their constructors and call the services; they do not access the database themselves.

**Services** contains the business logic for accounts, account types, customers, staff, users and transactions. Every service implements an interface from `Services/Interfaces` and works on the database only through the unit of work it is given.

**Data** manages the database connection, the generic repository and unit of work, lookup seeding and migrations.

**Models** contains SQLAlchemy entities, request and response models, constants and pagination types.

**Infrastructure** contains the composition root (dependency injection), logging and password hashing.

**Api** provides directories for future API routers and dependencies.

`Data/Interfaces` contains the repository and unit of work contracts. `Services/Interfaces` contains the service contracts.

```text
main.py → Application / ApplicationProcessing → Services (interfaces) → Unit of Work → Repository → SQLAlchemy → MySQL
```

## Dependency Injection

`Infrastructure/DependencyInjection/container.py` (`Container`) is the composition root. It creates the database once and the services once, and creates a new unit of work for every operation (`create_unit_of_work()`, a `UnitOfWorkFactory`).

Services hold no state and no database session. The caller owns the unit of work: it enters it, passes it to every service call and decides where a business operation starts and ends — the shape an API request dependency will have.

```python
container = Container()

async with container.create_unit_of_work() as unit_of_work:
    account = await container.account_service.get_account_details_by_account_number(unit_of_work, "2600000001")
```

`main.py` builds the container, seeds missing lookup rows, wires the application classes with the factory and the services, and disposes of the database at the end.

## Service Layer

| Contract | Implementation | Purpose |
| --- | --- | --- |
| `IRoleAndClaimService` | `RoleAndClaimService` | Roles (create, rename, activate / deactivate, delete, filter; one or several at once), the role of each user (add to a user without one, change to another role, move every user of a role to another role, read) and claims of users and roles (add, edit, activate / deactivate - also several at once -, delete, read; a user's effective claims); building blocks `stage_user_in_role` and `stage_user_claims` for user creation |
| `IUserService` | `UserService` | Users shared by staff and customers, with their user type, record, role and claims: `stage_new_user` is the one way users are created; building blocks (`stage_*`, `ensure_*`) for the other services. Uses `IRoleAndClaimService` for roles and claims |
| `IStaffService` | `StaffService` | Staff members and their users (staff user type; staff, admin or super admin role) |
| `ICustomerService` | `CustomerService` | Customers, their users (customer user type and role) and accounts; opening, closing and deactivating accounts |
| `IAccountTypeService` | `AccountTypeService` | Account types |
| `IAccountService` | `AccountService` | Reading accounts and balances |
| `ITransactionService` | `TransactionService` | Funding, transfers and transaction history |

Every operation takes the caller's unit of work as its first argument. Operations that change data stage their changes and save them with one `save_changes_async()` before they return, so related rows (a user, its role and its customer record, both sides of a transfer) are saved together or not at all.

- **Users, user types and roles.** Every user belongs to one user type (customer or staff) and has one role (`UserRoles`). Every role belongs to one user type (`Roles.UserTypeId`), and a user can only have a role of its own user type — which roles a user type has is data, not a list in the code, so roles added later can be given to users. The services set the user type they create and take the role from the request: a staff member gets the staff user type and `StaffCreateRequest.role_id`, a customer the customer user type and `CustomerCreateRequest.role_id` - an active role of that user type (e.g. staff, admin or super admin; the customer role or a customer role added later). `UserCreateRequest` selects both. Users are created in one place, `UserService.stage_new_user()`: it resolves the record the user type needs (a `Staff` for the staff user type, a `Customer` for the customer user type, none for any other) and refuses a missing or wrong one, attaches the record through the user's navigation (`User.staff` / `User.customer`), has the role and claim service attach the role (`User.user_role`: an active role of the user's user type) and the request's claims (`User.claims`), and stages only the user. The staff service passes a new `Staff`, the customer service a new `Customer` and then attaches the first account (`User.accounts`); their one save writes the user and everything hanging off it, or nothing. When the customer's generated account number was taken meanwhile, the customer service stages the same user again with a new number: a user is checked, built and its password hashed once per creation, however many saves it takes. A user is never created without a role. Deleting a user (or a staff member or customer) deletes the user's claims and role first (`stage_user_deletion`).

- **Roles and claims.** `RoleAndClaimService` manages roles, the role of each user and claims. A role belongs to one user type; only an active role can be given to a user, and only to a user of that user type. A user always has an active role: `change_user_role` moves a user from its role to a new one (`UserRoleChangeRequest` requires the new role), `move_users_to_role` moves every user of a role to another one, no operation takes a role away without a replacement, and only a role nobody has can be deactivated. Row locks (`for_update`, held until the save) serialise concurrent role changes: `change_user_role` locks the new role and then the user's `UserRoles` row, `move_users_to_role` both roles in Id order, `add_user_to_role` and `toggle_role_active_status` the role - always roles before `UserRoles` rows, so these operations cannot deadlock each other. The seeded roles (recognised by their codes) cannot be deleted or deactivated, only renamed; a role that users have cannot be deleted, and a role's claims are deleted with it. Several roles or claims can be created, renamed, deleted, activated or deactivated in one call, all or nothing; an inactive claim does not count for its user or role. Claim types and values are normalised by the requests (`normalise_claim_type` / `normalise_claim_value`: e.g. `" get /API/Accounts/ "` becomes `"GET /api/accounts"`), so one claim is unique on every database. A user's effective claims are the active claims of its active role and its own active claims. Its operations save once, so they also work inside a transaction the caller began (the user service calls `stage_user_in_role` / `stage_user_claims` through dependency injection).
- **Seeded rows.** Rows the lookup seed adds (recognised by their codes, `Data/Seed/lookup_seed.is_seeded`) belong to the application: seeded roles and account types cannot be deleted.
- **Money.** Funding and transfers lock the account rows (`for_update`) before the balance changes; a transfer locks both accounts in one query, in primary-key order. The debit and the credit of a transfer share a `TransferReference`. Amounts and balances are `Decimal`.
- **Active accounts.** An account can only be funded, send or receive money while both the account and its owner are active. A deactivated customer cannot open accounts.
- **Queries.** Filtering, searching and paging run in the database. The non-paginated transaction list returns the 15 most recent matching transactions.
- **Helpers.** `Services/Extensions` holds the error translation (`exception_handler.py`) and the entity-to-response mapping (`response_mappers.py`); `Services/Handler/account_number.py` generates account numbers.

## Error Handling

Services raise the domain errors in `Services/Exceptions`, all derived from `ServiceError`; the unit of work then rolls back.

| Error | Meaning |
| --- | --- |
| `NotFoundError` | The record does not exist |
| `ConflictError` | A value is already in use |
| `DeleteRestrictedError` | Other records depend on the record (a `ConflictError`) |
| `BusinessRuleError` | A business rule forbids the operation |
| `InsufficientFundsError` | The balance does not cover the amount (a `BusinessRuleError`) |
| `InvalidInputError` | A value passed to a service is not valid |
| `PersistenceError` | The database refused the changes for another reason |

When the database refuses a save, `exception_handler.py` reads the kind of violation (MySQL error number, PostgreSQL SQLSTATE or SQLite message) and the constraint name, and raises the matching error: a unique violation is a conflict, a foreign key violation is a restricted delete or a missing record, a check violation is a business rule, anything else a persistence error.

Check constraint violations have their own messages (`CHECK_MESSAGES`), e.g. a staff record for a user that is not of the staff user type.

Error messages never contain email addresses or account numbers.

## Responses

Response models (`Models/Dtos/Response`) are pydantic models derived from `BaseResponse`; unknown fields are rejected. Identifiers have the type of their key column (`GuidId`, `IntegerId`: strict); money fields are `Decimal` (`Money`) and also accept floats, converted exactly. Accounts show whether they are active, and account responses whether their holder is. User responses show the user's user type and role (`UserResponse.user_type_id`, `user_type`, `role_id`, `role_name`).

## Password Hashing

`Infrastructure/security.py` hashes passwords with bcrypt. The cost is set by `BCRYPT_ROUNDS` (4 to 31, default 12). The services use the `*_async` functions, which run bcrypt in a worker thread so the event loop is not blocked.

## Database

SQLAlchemy 2.x is used for ORM mappings and database operations. Entity definitions use typed columns, relationships and foreign key constraints.

Major entities use UUID identifiers, while lookup entities retain integer identifiers where appropriate. Common entity fields are defined in `Models/Entities/base_entity.py`.

Alembic migrations are stored in `Data/Migrations`. Revision `79366144bc84` defines the initial schema for fresh database installations; revision `87878a138824` adds `Accounts.Active`; revision `faf8d4a5ab24` adds the user types, user roles and claims and moves the role of a user from `Users.RoleId` to `UserRoles`; revision `3c9e1a7d5b42` adds the `Code` of the lookup tables, the user type of every role (`Roles.UserTypeId`) and `Roles.Active`.

Revision `8d2f6b1c4e90` makes the database enforce the user type of a user's role (`UserRoles.UserTypeId` and the foreign keys to `Users (Id, UserTypeId)` and `Roles (Id, UserTypeId)`).

Naming: module files are snake_case (PEP 8, e.g. `Models/Entities/staff.py`, `Services/Implementations/user_service.py`), classes PascalCase; request models are named `<Entity><Action>Request` (`UserCreateRequest`, `UserUpdateRequest`, `StaffCreateRequest`, ...). Relationships are named in snake_case (`Staff.user` / `User.staff`, like `Customer.user` / `User.customer`), columns in PascalCase, so include paths look alike for every entity (e.g. `"user.user_type"`).

### Users, User Types, Roles and Claims

| Table | Purpose |
| --- | --- |
| `UserTypes` | The kind of user: Customer (1, `CUSTOMER`) or Staff (2, `STAFF`); `Users.UserTypeId` is required |
| `Roles` | Customer (1, `CUSTOMER`), Staff (2, `STAFF`), Admin (3, `ADMIN`), SuperAdmin (4, `SUPER_ADMIN`) and any role added later; each belongs to one user type (`Roles.UserTypeId`: the customer role to Customer, the others to Staff) and can be deactivated (`Active`) |
| `UserRoles` | The role of a user: one row per user (`UserId` unique); `UserTypeId` is the user type of both the user and the role (foreign keys to `Users (Id, UserTypeId)` and `Roles (Id, UserTypeId)`), so the database refuses a role of another user type |
| `UserClaims` | Claims (endpoints) given to a user in addition to the claims of its role |
| `RoleClaims` | The claims of a role: every user with the role has them |

A staff record can only belong to a user of the staff user type and a customer record to a user of the customer user type (`Staff.UserTypeId` / `Customers.UserTypeId`, fixed by a check constraint and part of a foreign key to `Users (Id, UserTypeId)`), so a user is never both. `UserTypes`, `Roles`, `UserRoles`, `UserClaims` and `RoleClaims` have an `Active` flag. Every foreign key is `ON DELETE RESTRICT`.

The lookup rows (user types, roles, account types, transaction types, modes and statuses) use the identifiers in `Models/Constants/app_constants.py`. Every lookup row has a `Code`: a unique, stable identifier (e.g. `SUPER_ADMIN`) that is given when the row is created and never changed — the requests that create a row carry it (`RoleCreateRequest`, `UserTypeCreateRequest`, `AccountTypeCreateRequest`), the requests that edit one do not (`RoleUpdateRequest`, `UserTypeUpdateRequest`, `AccountTypeUpdateRequest`). `Data/Seed/lookup_seed.py` recognises its rows by identifier and code, not by name (a seeded row can be renamed); it adds the rows that are missing when the application starts — all of them on the first run — and stops with a `LookupSeedError` when the lookup data contradicts the seed.

## Data Access

The generic repository and the unit of work are the data access layer for all entities.

| Contract | Implementation | Purpose |
| --- | --- | --- |
| `Data/Interfaces/i_repository.py` — `IRepository[TEntity]` | `Data/Implementations/repository.py` — `Repository` | CRUD operations and queries for one entity type |
| `Data/Interfaces/i_unit_of_work.py` — `IUnitOfWork` | `Data/Implementations/unit_of_work.py` — `UnitOfWork` | One session for a business operation, repositories for every entity, saving staged changes, transactions |

**Repository.** Operations are named add, update, delete, get and save, in `_single` and `_range` forms. Operations without a suffix stage a change; operations ending in `_async` are awaited and persist their own data at once. Queries accept filters, includes, ordering, skip / take, paging and row locking. `count_async`, `sum_async` and `exists_async` accept criteria or a statement built from `query()`.

**Unit of Work.** Used with `async with`. It creates the repositories (for example `unit_of_work.accounts`, `unit_of_work.user_roles`), persists all staged changes in one transaction with `save_changes_async()`, discards them with `rollback_async()`, and closes its session when the block ends.

```python
async with UnitOfWork() as unit_of_work:
    account = await unit_of_work.accounts.get_single_async(Account.AccountNumber == account_number, for_update=True)
    unit_of_work.accounts.update_single(account, {"Balance": account.Balance + amount})
    unit_of_work.transactions.add_single(transaction)
    await unit_of_work.save_changes_async()  # one commit for both changes
```

The services use the staged operations and one `save_changes_async()` per operation; the `_async` write operations commit at once and would release the row locks of the unit of work.

**Transactions.** For changes to two or more tables that must be persisted together, the unit of work has `begin_transaction_async()`, `commit_transaction_async()` and `rollback_transaction_async()`. Between the begin and the commit or rollback, every repository operation runs on the unit of work's session in one database transaction: `save_changes_async()` and the `_async` operations write into it without committing, and `commit_transaction_async()` also writes what is still staged and commits once. A failure inside the transaction rolls all of it back (the transaction can then no longer be committed); leaving the `async with` block without a commit rolls it back. Transactions are not nested.

```python
async with UnitOfWork() as unit_of_work:
    await unit_of_work.begin_transaction_async()
    try:
        user = await unit_of_work.users.add_single_async(User(...))        # written, not committed
        unit_of_work.customers.add_single(Customer(UserId=user.Id, ...))  # staged
        await unit_of_work.commit_transaction_async()                      # both rows, one commit
    except Exception:
        await unit_of_work.rollback_transaction_async()                    # neither row
        raise
```

## Testing

Tests are separated into unit and integration suites.

Unit tests cover request and response validation, entity mappings, relationships, column types, migration definitions, the repository and unit of work (with its transactions), lookup seeding, the services, their helpers, password hashing and the composition root. The repository, unit of work, seeding and service tests (`tests/unit/Data`, `tests/unit/Services`) run on an in-memory SQLite database; the relationships and constraints of the user, user type, role and claim tables are tested there too (`tests/unit/Data/Repository/test_user_access_tables.py`). The migration tests render the revisions as MySQL SQL and compare the resulting schema with the entities; the data a revision moves is checked by running its data statements on SQLite. Integration tests cover database-related functionality and are maintained separately.
