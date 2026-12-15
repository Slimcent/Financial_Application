# 009 — Role Locks, Active Roles and Customer Roles

## Summary

Fixed the open points of [008](008-user-creation-through-navigations.md) about roles and customer creation: concurrent role changes are serialised by row locks, only a role that no user has can be deactivated (with a new operation to move every user of a role to another role), a customer's role comes from the request instead of being fixed in the code, and a customer creation that retries its save builds the user - and hashes its password - only once.

That a user must have a staff or customer record and a role cannot be enforced by MySQL; the user service keeps enforcing it (see Database Enforcement).

## Row Locks for Role Changes

`RoleAndClaimService.change_user_role()` checked "the user has `role_id`" on a plain read, so two changes of the same user at the same moment could both pass it, and the last one won. It now reads with `for_update` (`SELECT ... FOR UPDATE`):

1. the new role (it cannot be deactivated while it is being given);
2. the user's `UserRoles` row; then it checks that the user has `role_id`.

The locks are held by the unit of work's database transaction - from its first read to the save, or until `commit_transaction_async()` inside a transaction the caller began - so a second change of the same user waits for the first one and then finds the role the first one gave: it is refused (`NotFoundError`) unless it expected that role. No separate unit of work transaction is needed.

Other locks: `move_users_to_role()` locks both roles in Id order, `add_user_to_role()` and `toggle_role_active_status()` lock the role. Every role operation locks roles before `UserRoles` rows, so they cannot deadlock each other.

## Only Unused Roles Are Deactivated

- `toggle_role_active_status()` refuses to deactivate a role that users have (`BusinessRuleError`, with the number of users): a user's role is always active. Seeded roles are still never deactivated; an inactive role can always be activated.
- New `move_users_to_role(unit_of_work, RoleUsersMoveRequest(role_id, new_role_id))`: every user of a role moves to another role - active, of the same user type - in one save (all of them or none; the `UserRoles` rows are changed in batches and keep their user type); returns the number of users moved. Typically used before a role is deactivated or deleted.
- `UserRoles.Active` keeps its default (true); with these rules no operation needs to change it.

## Customer Roles From the Request

`CustomerCreateRequest.role_id` (required) selects the customer's role: an active role of the customer user type - the seeded customer role or one added later (e.g. a premium customer role). The customer service still sets the customer user type; the role and claim service checks the role (missing: `NotFoundError`; inactive or of another user type: `BusinessRuleError`).

## One User Per Customer Creation

The account number retry of `CustomerService.create_customer()` used to stage a new user on every attempt - checking it and hashing its password again. Now the user (with its customer record, role and first account) is built once; a failed save leaves those objects new again, so a retry only draws a new account number and stages the same user again.

## Database Enforcement

That a user has a staff or customer record, and a role, can only be checked once every row of the new user exists, i.e. when the transaction commits. MySQL has no deferrable constraints, its triggers run for each row as it is written (they cannot see the rows written after it), and check constraints cannot read other tables; a foreign key from `Users` to its record or role would need each row to be written before the other. It is therefore enforced by `UserService.stage_new_user()`, the only way users are created. The database does enforce that the record and the role belong to the user's user type (composite foreign keys) and that a user has at most one of each (unique keys).

## Changed Files

- `Services/Implementations/role_and_claim_service.py`, `Services/Interfaces/i_role_and_claim_service.py`: locks in `change_user_role`, `add_user_to_role`; deactivation check; `move_users_to_role`.
- `Services/Implementations/customer_service.py`, `Services/Interfaces/i_customer_service.py`: role from the request; the user built once.
- `Models/Dtos/Request/customer_create_request.py` (`role_id`), `Models/Dtos/Request/role_users_move_request.py` (new).

## Testing

- Role and claim service: a role that users have cannot be deactivated, and can be once they have moved; an inactive role can be activated; `change_user_role` locks the new role and then the user's role row; a second change based on the old role is refused instead of applied; `add_user_to_role` locks the role; `move_users_to_role` (all users of the role, the same rows, one save, none on failure, inactive / other user type / missing roles refused, both roles locked in Id order, effective claims after the move).
- Customer service: the role comes from the request (a customer role added later can be chosen; staff roles, missing and inactive roles refused); the user is built and its password hashed once, whether the retry succeeds or gives up; the user saved after a retry is complete.
- Requests: `CustomerCreateRequest.role_id` is required; `RoleUsersMoveRequest` (`test_role_users_move_request.py`).
- Each fix was checked by breaking it on purpose: the tests above fail without it.
- Verified all 3,991 unit tests locally.

## Open Points

- User creation does not lock the role it gives (that would make every creation with that role wait for the previous one, password hashing included): a role deactivated at the very moment a user is created with it can still be given.
- There is no service for user types yet, so `UserService.create_user` (user types without a record) is only usable for user types added directly in the database.
- SQLite ignores row locks: the tests check that the locks are requested; how MySQL holds them needs integration tests.
- The migrations have not been run against MySQL.
