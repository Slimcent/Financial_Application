# 005 — User Types, Roles and Claims

## Summary

Added the tables for authentication and authorisation — `UserTypes`, `UserRoles`, `UserClaims` and `RoleClaims` — and moved the role of a user from `Users.RoleId` to `UserRoles`. Every user belongs to one user type (customer or staff) and has one role. The user, staff and customer services create users with the user type and the role selected in the request, show both in their responses, and delete a user's role and claims with the user. No authentication or authorisation is performed yet.

## Added

- Entities `UserType`, `UserRole`, `UserClaim`, `RoleClaim` (`Models/Entities/user_type.py`, `user_role.py`, `user_claim.py`, `role_claim.py`) and their repositories in the unit of work (`user_types`, `user_roles`, `user_claims`, `role_claims`).
- `Users.UserTypeId` (required); `Staff.UserTypeId` and `Customers.UserTypeId` (fixed to the staff / customer user type).
- Migration `Data/Migrations/versions/faf8d4a5ab24_add_user_types_roles_and_claims.py`.
- `AppConstants`: `CustomerUserTypeId` (1), `StaffUserTypeId` (2), `AdminRoleId` (3), `SuperAdminRoleId` (4) and `UserTypeRoleIds` (the roles each user type can have).
- Seeding of the user types (Customer, Staff) and of the Admin and SuperAdmin roles.
- Requests `UserTypeRequest`, `UserRoleRequest`, `UserClaimRequest`, `RoleClaimRequest`; responses `UserTypeResponse`, `UserRoleResponse`, `UserClaimResponse`, `RoleClaimResponse`.
- `IUserService.change_user_role()` and the building block `IUserService.stage_user_deletion()`.
- `USER_INCLUDES` in `Services/Extensions/response_mappers.py`; messages for the check constraints `ck_Staff_user_type_staff` and `ck_Customers_user_type_customer`.

## Changed

- `UserRequest`, `StaffCreateRequest`, `CustomerRequest`: `user_type_id` and `role_id` are required; the role must fit the user type (a customer: the customer role; a staff member: staff, admin or super admin). A staff request creates the staff user type, a customer request the customer user type.
- `UserResponse`: `user_type_id` and `user_type`; `role_id` and `role_name` come from the user's `UserRoles` row.
- `UserService.stage_new_user()` returns the new user (with `user_type` and `user_role`) and stages its `UserRoles` row; it refuses a user type that does not exist or is not active, and a role that does not exist or does not fit the user type.
- `StaffService` / `CustomerService`: the user type and role come from the request; responses and lists load the user type and role; deleting a staff member or customer deletes the user's role and claims too.
- `StaffApplication.create_staff()` takes the user type and the role.

## Removed

- `Users.RoleId` (and its index and foreign key); `User.Role` and `Role.Users`.
- The checks for a customer who is also a staff member (and the reverse): a user belongs to one user type, so the database refuses the second record.
- Raw SQL code that read `Users.RoleId`: `Data/SqlQueries/user_sql_queries.py`, `staff_sql_queries.py`, `customer_sql_queries.py` and `Data/Implementations/account_repository.py`.

## Schema

| Table | Key | Columns and constraints |
| --- | --- | --- |
| `UserTypes` | integer (lookup) | `Name` unique, `Active` |
| `UserRoles` | GUID | `UserId` unique (one role per user) → `Users`, `RoleId` → `Roles`, `Active` |
| `UserClaims` | GUID | `UserId` → `Users`, `ClaimType`, `ClaimValue`, `Active`; unique (`UserId`, `ClaimType`, `ClaimValue`) |
| `RoleClaims` | GUID | `RoleId` → `Roles`, `ClaimType`, `ClaimValue`, `Active`; unique (`RoleId`, `ClaimType`, `ClaimValue`) |
| `Users` | | `UserTypeId` → `UserTypes` (required); unique (`Id`, `UserTypeId`) |
| `Staff` / `Customers` | | `UserTypeId` fixed by a check constraint; (`UserId`, `UserTypeId`) → `Users` (`Id`, `UserTypeId`) |

- Every foreign key is `ON DELETE RESTRICT`: a user type, role or user in use cannot be deleted. The user service deletes a user's claims and role before the user.
- A staff record can only belong to a user of the staff user type and a customer record to a user of the customer user type; the user type of a user with such a record cannot change.
- A claim's value is an endpoint (e.g. `GET /api/accounts`); a user has the claims of its role and its own claims.

## Migration

Revision `faf8d4a5ab24` (on top of `87878a138824`):

1. Creates `UserTypes` and inserts Customer (1) and Staff (2).
2. Adds `Users.UserTypeId` and fills it in: the type of the user's staff or customer record; without a record, Staff for a staff role (Staff, Admin, SuperAdmin), Customer otherwise. Then makes it required, with its index, unique key and foreign key.
3. Creates `UserRoles` and copies every user's `RoleId` into it; drops `Users.RoleId`.
4. Adds `UserTypeId`, the check constraint, the index and the foreign key to `Staff` and `Customers`.
5. Creates `UserClaims` and `RoleClaims`.

Every new table gets the `UpdatedAt` trigger. Before changing anything, the upgrade stops if a user has both a staff and a customer record. The downgrade restores the previous schema and gives every user its role back in `Users.RoleId`.

## Fixes Found by Testing

- The migration gave users without a staff or customer record the customer user type when their role was Admin or SuperAdmin; it now treats every staff role as the staff user type.

## Testing

- Entities: `tests/unit/Models/Entities` (`test_user_type.py`, `test_user_role.py`, `test_user_claim.py`, `test_role_claim.py`; updated users, roles, staff, customers and the shared relationship tests).
- Database relationships and constraints on SQLite: `tests/unit/Data/Repository/test_user_access_tables.py` (one user type and one role per user, claims of users and roles, staff and customer records and their user types, deletes refused while in use).
- Migration: `tests/unit/Data/Migrations/test_faf8d4a5ab24_add_user_types_roles_and_claims.py` (schema, statement order, the data moved on upgrade and downgrade run on SQLite, the check for users with both records); the migration helper understands constraint, modify and data statements.
- Requests and responses (pydantic): the user creation requests' user type and role rules and the new request and response models.
- Services: user type and role on creation, `change_user_role`, deletion of a user's role and claims, all-or-nothing saves, responses; seeding of the user types and roles.
- Verified all 3,322 unit tests locally.

## Open Points

- The migration has not been run against MySQL.
- There are no operations yet to manage user types, user claims and role claims, and nothing reads the claims: authentication and authorisation come later.
- Inactive roles or claims (`Active`) have no effect yet.
