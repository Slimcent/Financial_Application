# 006 — Lookup Codes and Role User Types

## Summary

Prepared the roles for a role management service. Which roles a user type has is no longer fixed in the code (`AppConstants.UserTypeRoleIds`): every role belongs to one user type (`Roles.UserTypeId`), so a role created later can be given to the users of its user type. Roles can be deactivated (`Roles.Active`). Every seeded lookup table has a `Code`, a stable identifier the seeding recognises its rows by instead of their names, so seeded rows can be renamed. The staff and customer services set the user type (and, for customers, the role) themselves instead of taking it from the request. Relationships are named consistently in snake_case (`Staff.user` / `User.staff`).

No role management operations were added yet: creating, renaming, activating and deactivating roles will be part of the role service.

## Added

- `Code` (unique, required) on `UserTypes`, `Roles`, `AccountTypes`, `TransactionTypes`, `TransactionModes`, `TransactionStatuses`.
- `Roles.UserTypeId` (required, foreign key to `UserTypes`, indexed) with the relationships `Role.user_type` / `UserType.roles`; `Roles.Active`.
- Migration `Data/Migrations/versions/3c9e1a7d5b42_add_lookup_codes_and_role_user_types.py`.
- `Code` field type in `Models/Dtos/Request/base_request.py`: letters, digits and single underscores, starting with a letter, up to 50 characters, normalised to upper case (e.g. `super_admin` → `SUPER_ADMIN`).
- Requests `RoleCreateRequest` (code, name, user type) / `RoleUpdateRequest` (name), `UserTypeCreateRequest` / `UserTypeUpdateRequest`, `AccountTypeCreateRequest` / `AccountTypeUpdateRequest`: the code is given when a row is created and is not part of the requests that edit one.
- `code` in `RoleResponse`, `UserTypeResponse` and `AccountTypeResponse`; `user_type_id` and `active` in `RoleResponse`.
- `SeedRow` in `Data/Seed/lookup_seed.py` (code, name and other columns of a seeded row).

## Changed

- `UserService`: a role must belong to the user's user type (`Roles.UserTypeId`), checked when a user is created (`stage_new_user`) and when a role is changed (`change_user_role`); `BusinessRuleError` otherwise.
- `StaffCreateRequest`: no `user_type_id` (the staff service sets the staff user type); `role_id` is any role of the staff user type.
- `CustomerRequest`: no `user_type_id` and no `role_id` (the customer service sets the customer user type and the customer role).
- `UserRequest`: only validates the identifiers; the role rule is the service's.
- `AccountTypeService.add_account_type()` takes an `AccountTypeCreateRequest` (code and name; `ConflictError` if either is in use), `update_account_type()` an `AccountTypeUpdateRequest` (the code never changes). `AccountTypesApplication.create_account_type()` takes the code.
- `StaffApplication.create_staff()` no longer takes a user type.
- Lookup seeding: rows are recognised by identifier and code; renamed rows are accepted (no warning); the user types are seeded before the roles, which refer to them; seeded roles get their user type. A `LookupSeedError` lists a required identifier held by another code, a required code held by another identifier, or the name of a missing row taken by another row.
- Relationships `Staff.User` / `User.Staff` renamed to `Staff.user` / `User.staff` (include paths `"user.user_type"`, `"user.staff"`); every relationship is snake_case.

## Removed

- `AppConstants.UserTypeRoleIds` and `check_role_for_user_type` (the pydantic role rule of `UserRequest`, `StaffCreateRequest` and `CustomerRequest`).
- `RoleRequest`, `UserTypeRequest` and `AccountTypeRequest` (replaced by the create and update requests).

## Schema

| Table | Change |
| --- | --- |
| `UserTypes`, `AccountTypes`, `TransactionTypes`, `TransactionModes`, `TransactionStatuses` | `Code` VARCHAR(50), required, unique (`uq_<Table>_Code`) |
| `Roles` | `Code` (as above); `UserTypeId` INTEGER, required, `ix_Roles_UserTypeId`, `fk_Roles_UserTypeId_UserTypes` (`ON DELETE RESTRICT`); `Active` BOOL, default true |

Seeded codes: user types `CUSTOMER`, `STAFF`; roles `CUSTOMER`, `STAFF`, `ADMIN`, `SUPER_ADMIN`; account types `SAVINGS`, `CURRENT`; transaction types `DEPOSIT`, `TRANSFER`, `WITHDRAWAL`; modes `CREDIT`, `DEBIT`; statuses `PENDING`, `COMPLETED`, `FAILED`.

A user type with roles cannot be deleted (`Roles.UserTypeId` restricts deletes).

## Migration

Revision `3c9e1a7d5b42` (on top of `faf8d4a5ab24`):

1. Stops before changing anything if a user has a role that would belong to another user type (e.g. a customer with the admin role).
2. For every lookup table: adds `Code`, fills it in — the seed's code for the seeded identifiers, `<TABLE PREFIX>_<Id>` for any other row (e.g. `ACCOUNT_TYPE_5`) — then makes it required and unique.
3. Adds `Roles.UserTypeId` and fills it in: Customer for the customer role, Staff for the staff, admin and super admin roles (the former `AppConstants.UserTypeRoleIds`), and for any other role the user type of the users who have it (Customer if nobody has it); then makes it required, with its index and foreign key.
4. Adds `Roles.Active` (existing roles stay active).

The downgrade removes the columns, the constraints and the index again.

## Fixes Found by Testing

- Several repository and unit of work tests stage a role with a name that is taken to make a save fail. With `Code` and `UserTypeId` required, those saves would still have failed — but on the missing columns, not on the name — and the tests would have kept passing without testing what they describe. The roles they build now have every required column (`make_role()` in `tests/unit/Data/conftest.py`), so the taken name remains the only reason for the failure.

## Testing

- Entities: the new columns, constraints and relationships; a test that every relationship name is snake_case.
- Requests: the create and update requests (codes normalised and validated; codes and role user types cannot be sent when editing); staff and customer requests refuse `user_type_id` / `role_id`.
- Database: roles belong to exactly one user type, role and user type codes are unique and required, new roles are active, a user type with roles cannot be deleted.
- Seeding: codes, renamed rows, the seed order, the new contradictions.
- Migration: `tests/unit/Data/Migrations/test_3c9e1a7d5b42_add_lookup_codes_and_role_user_types.py` (schema, statement order, codes and role user types filled in on SQLite, the check that stops the upgrade, downgrade). The tests of earlier revisions compare each revision with the entities as they were at that revision (`entity_schema_at` in `tests/unit/Data/Migrations/conftest.py`).
- Services: a role added later can be given to users of its user type and is refused for the other user type; staff and customer services set the user types; account type codes.
- Verified all 3,547 unit tests locally.

## Open Points

- There are no role operations yet (create, rename, activate, deactivate, delete): they belong to the role service. The seeded roles are recognised by their codes; the role service should refuse deleting them.
- Inactive roles (`Roles.Active = False`) can still be given to users: the role service or the user service should refuse them.
- The customer service gives every customer the seeded customer role (`AppConstants.CustomerRoleId`), even if other roles of the customer user type exist.
- The database does not enforce that a user's role belongs to the user's user type; the user service checks it.
- The seeded account types can still be deleted through `AccountTypeService` (the seeding adds them again at the next start).
- The migration has not been run against MySQL.
