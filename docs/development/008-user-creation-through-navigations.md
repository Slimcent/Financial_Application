# 008 — User Creation Through Navigations

## Summary

Users are now created in one place, `UserService.stage_new_user()`, through the navigations of the `User` entity: the staff or customer record (`User.staff` / `User.customer`), the role (`User.user_role`), the user's own claims (`User.claims`) and a customer's first account (`User.accounts`) are attached to the new user, and only the user is staged. SQLAlchemy writes every row reachable from it and fills in the foreign keys, so the caller's one save creates all of them or none. The user type decides which record a user needs; a user is never created without an active role of its user type.

Roles are managed by the role and claim service only: `UserService.change_user_role()` was removed, the user service asks the role and claim service for a new user's role and claims (dependency injection), and a user's role is only ever replaced, never taken away. Claims can be activated and deactivated, one at a time or several at once.

The `User` entity already had the navigations `user_role` and `claims` (added in [005](005-user-types-roles-and-claims.md)); no schema change was needed.

## User Creation

`UserService.stage_new_user(unit_of_work, request, record=None)`:

1. The user type must exist and be active.
2. The user type decides the record: a new `Staff` for the staff user type, a new `Customer` for the customer user type, none for any other user type (`RECORD_OF_USER_TYPE`). A missing record, one of the other kind, or one that is not new is refused (`BusinessRuleError`).
3. The email address must be free.
4. The user is built with its user type, and the record is attached (`user.staff` / `user.customer`).
5. The role and claim service attaches the role (`stage_user_in_role`: the role must exist, be active and belong to the user type) and the request's claims (`stage_user_claims`).
6. The password is hashed - last, so a refused request costs no hashing.
7. Only the user is staged (`unit_of_work.users.add_single(user)`).

| Caller | Record | Also attached | Save |
| --- | --- | --- | --- |
| `StaffService.create_staff` | `Staff(Position=...)` | the request's claims (optional) | one save |
| `CustomerService.create_customer` | `Customer(Address=...)` | the first account (`user.accounts`) | one save (retried with a new account number if the number was taken meanwhile) |
| `UserService.create_user` | none (user types without a record only) | the request's claims (optional) | one save |

`create_user` refuses the staff and customer user types: their users are created by the staff and customer services. No explicit unit of work transaction is needed - one save is one database transaction - and the operations still join a transaction the caller began.

The unique constraints a new user can violate (email, role, claims) have one set of messages, `USER_CONFLICT_MESSAGES` in `Services/Extensions/exception_handler.py`, used by the user, staff and customer services (the staff service no longer reports every conflict as an email address in use).

## Roles

- `RoleAndClaimService.stage_user_in_role()`: for a new user, attaches the role through `user.user_role` (written with the user); for a saved user, stages the `UserRoles` row.
- `RoleAndClaimService.change_user_role(unit_of_work, UserRoleChangeRequest(user_id, role_id, new_role_id))`: moves a user from its role to another one. The new role is required (and must differ from the current one), must exist, be active and belong to the user's user type; the user must have `role_id`. The same `UserRoles` row gets the new role, in one save: the user is never without a role. A user can leave an inactive role for an active one.
- `remove_user_from_role()` was removed: it would have left a user without a role.
- `add_user_to_role()` remains for a user without a role (e.g. one from before roles were required).
- `UserService.change_user_role()` was removed: roles belong to the role and claim service.

## Claims

- `stage_user_claims()`: for a new user, attaches the claims through `user.claims`; for a saved user, stages them unless the user has them already. A claim given twice is refused.
- `toggle_user_claim_active_status`, `toggle_role_claim_active_status`: one claim.
- `deactivate_user_claims`, `activate_user_claims`, `deactivate_role_claims`, `activate_role_claims`: several claims at once (1 to `MAX_BATCH_SIZE` identifiers, each once: `GuidIds`), all or nothing; a missing claim changes none.
- Inactive claims do not count in a user's effective claims.

## Requests

- `UserCreateRequest` and `StaffCreateRequest`: optional `claims` (a list of `ClaimRequest`, normalised, each claim once, at most `MAX_BATCH_SIZE`). `CustomerCreateRequest` has none: customers get their claims from the customer role.
- `UserRoleChangeRequest` (`user_id`, `role_id`, `new_role_id`; the new role must be another role).
- `ClaimRequests` / `NonEmptyClaimRequests` in `claim_request.py`, used by `UserClaimsRequest`, `RoleClaimsRequest` and the create requests; `GuidIds` in `base_request.py`.

## Dependency Injection

`Container` creates the role and claim service first and passes it to `UserService(role_and_claim_service)`; the staff and customer services keep receiving the user service.

## Testing

- `tests/unit/Services/test_role_and_claim_service.py` (new): every operation of the role and claim service - creating (one or several, conflicts also when they arise during the save, all or nothing), reading and filtering, renaming (one or several, no swapped names), activating and deactivating (seeded roles refused), deleting (with claims; seeded roles and roles in use refused; all or nothing), the role of a user (read, add, change - new role required, active, of the user type; the current role must match), the building blocks for user creation (through the navigations for a new user), claims of users and roles (add, edit, delete, activate / deactivate one or several, all or nothing), effective claims (inactive claims, inactive role, inactive user role), one save per operation and error messages.
- `tests/unit/Services/test_user_service.py`: `create_user` for a user type without a record (Partner), refusal of staff and customer user types, the record rules of `stage_new_user`, only the user staged (record, role and claims through the navigations), missing / inactive / other user type's roles refused, claims created with the user, all or nothing (role or claim insert refused), no hashing for refused requests, the role and claim service used through dependency injection.
- `tests/unit/Services/test_staff_service.py`, `test_customer_service.py`: the record and the account go with the user (nothing staged separately), inactive roles refused, staff created with claims, all or nothing.
- Requests: `test_user_role_change_request.py`, `test_claim_request.py`, `test_user_claims_request.py`, `test_role_claims_request.py`, `test_roles_create_request.py`, `test_roles_update_request.py`, `test_role_filter_request.py` (new); claims of `UserCreateRequest` and `StaffCreateRequest`.
- Container: the user service gets the container's role and claim service.
- Verified all 3,938 unit tests locally.

## Open Points

- The customer service's retry for a taken account number stages the whole user again, and so hashes the password again, on each attempt.
- `change_user_role` does not lock the user's role row: two changes of the same user at the same moment can both pass the "user has `role_id`" check (the last one wins).
- A deactivated role stays with its users (only its claims stop counting); there is no operation to move all users of a role to another role at once, and no operation to deactivate a user's role row (`UserRoles.Active`).
- The database does not require a staff or customer record, or a role, for a user: the user service enforces it.
- There is no service to create user types, so `create_user` (user types without a record) is only usable for user types added directly in the database.
- The migrations have not been run against MySQL.
