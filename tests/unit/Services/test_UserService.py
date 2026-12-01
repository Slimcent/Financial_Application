"""UserService (Services/Implementations/UserService.py), run through a unit of work on the SQLite test database.

The `bank` rows (tests/unit/Data/conftest.py): customers Ada, Ben and Cy (customer user type, customer role) and staff
member Dee (staff user type, staff role), each with accounts; Ada's and Ben's savings accounts have a deposit.
"""
import uuid
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select, update

from Data.Implementations.unit_of_work import UnitOfWork
from Infrastructure.Security import verify_password
from Models.Constants.AppConstants import AppConstants
from Models.Dtos.Request.UpdateUserRequest import UpdateUserRequest
from Models.Dtos.Request.UserRequest import UserRequest
from Models.Dtos.Request.UserRoleRequest import UserRoleRequest
from Models.Dtos.Response.UserResponse import UserResponse
from Models.Entities import Account, Role, User, UserClaim, UserRole, UserType
from Services.Exceptions.domain_exceptions import (BusinessRuleError, ConflictError, DeleteRestrictedError,
                                                   NotFoundError, PersistenceError)
from Services.Implementations import UserService as user_service_module
from Services.Implementations.UserService import UserService
from Services.Interfaces.i_user_service import IUserService
from tests.unit.Services.conftest import SERVICE_TEST_MARKS
from tests.unit.Services.service_contract import assert_implements, assert_takes_the_unit_of_work_first, operations

pytestmark = SERVICE_TEST_MARKS

MISSING_USER_ID = uuid.UUID(int=404)


def _user_request(email="example10@example.com", user_type_id=AppConstants.CustomerUserTypeId,
                  role_id=AppConstants.CustomerRoleId):
    return UserRequest(last_name="Turing", first_name="Alan", email=email, user_type_id=user_type_id, role_id=role_id,
                       password="Str0ng#Pass")


def _update_request(email="example8@example.com"):
    return UpdateUserRequest(last_name="Turing", first_name="Alan", email=email)


async def _user_count(persisted):
    return await persisted.count(User)


async def _user_and_role_counts(persisted):
    return await persisted.count(User), await persisted.count(UserRole)


async def _role_of(persisted, user_id):
    """The RoleId of every UserRoles row of the user (a user has one)."""
    return [user_role.RoleId for user_role in await persisted.all(select(UserRole).where(UserRole.UserId == user_id))]


@pytest.fixture
def set_user_type_active(session_factory):
    """Activate or deactivate a user type (committed, outside the unit of work under test)."""

    async def _set_user_type_active(user_type_id, active):
        async with session_factory() as session:
            await session.execute(update(UserType).where(UserType.Id == user_type_id).values(Active=active))
            await session.commit()

    return _set_user_type_active


@pytest.fixture
def other_user_type(session_factory):
    """Add a user type that AppConstants.UserTypeRoleIds does not know (committed); returns its Id."""

    async def _other_user_type():
        async with session_factory() as session:
            user_type = UserType(Name="Partner")
            session.add(user_type)
            await session.commit()
            return user_type.Id

    return _other_user_type


@pytest.fixture
def created_user_id(user_service, session_factory):
    """Create a user with no staff or customer record, accounts or transactions (in a unit of work of its own)."""

    async def _created_user_id(email="example11@example.com"):
        async with UnitOfWork(session_factory) as unit_of_work:
            return await user_service.create_user(unit_of_work, _user_request(email=email))

    return _created_user_id


# ---------------------------------------------------------------------------
# Contract
# ---------------------------------------------------------------------------

def test_implements_its_interface():
    assert_implements(UserService, IUserService)


@pytest.mark.parametrize("name", operations(IUserService))
def test_every_operation_takes_the_callers_unit_of_work(name):
    assert_takes_the_unit_of_work_first(UserService, IUserService, name)


# ---------------------------------------------------------------------------
# create_user / stage_new_user
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestCreateUser:
    async def test_creates_the_user_and_returns_its_id(self, user_service, unit_of_work, persisted, save_spy):
        user_id = await user_service.create_user(unit_of_work, _user_request())

        stored = await persisted.get(User, user_id)
        assert isinstance(user_id, uuid.UUID)
        assert (stored.LastName, stored.FirstName, stored.Email, stored.UserTypeId, stored.Active) == \
            ("Turing", "Alan", "example10@example.com", AppConstants.CustomerUserTypeId, True)
        save_spy.assert_awaited_once()

    async def test_user_gets_its_user_type_and_exactly_one_role_in_the_same_save(self, user_service, unit_of_work,
                                                                                 persisted, save_spy):
        user_id = await user_service.create_user(unit_of_work, _user_request())

        assert (await persisted.get(User, user_id)).UserTypeId == AppConstants.CustomerUserTypeId
        assert await _role_of(persisted, user_id) == [AppConstants.CustomerRoleId]
        save_spy.assert_awaited_once()

    @pytest.mark.parametrize("role_id", [AppConstants.StaffRoleId, AppConstants.AdminRoleId,
                                         AppConstants.SuperAdminRoleId], ids=["staff", "admin", "super-admin"])
    async def test_staff_user_gets_the_selected_staff_role(self, user_service, unit_of_work, persisted, role_id):
        user_id = await user_service.create_user(unit_of_work, _user_request(
            user_type_id=AppConstants.StaffUserTypeId, role_id=role_id))

        assert (await persisted.get(User, user_id)).UserTypeId == AppConstants.StaffUserTypeId
        assert await _role_of(persisted, user_id) == [role_id]

    async def test_user_and_role_are_saved_all_or_nothing(self, user_service, unit_of_work, persisted,
                                                          failing_trigger):
        await failing_trigger("BEFORE INSERT ON UserRoles")
        before = await _user_and_role_counts(persisted)

        with pytest.raises(PersistenceError):
            await user_service.create_user(unit_of_work, _user_request())

        assert await _user_and_role_counts(persisted) == before
        assert await persisted.count(User, User.Email == "example10@example.com") == 0

    async def test_unknown_user_type_is_not_found(self, user_service, unit_of_work, persisted, save_spy):
        before = await _user_and_role_counts(persisted)

        with pytest.raises(NotFoundError, match="User type with Id 99"):
            await user_service.create_user(unit_of_work, _user_request(user_type_id=99, role_id=1))

        assert await _user_and_role_counts(persisted) == before
        save_spy.assert_not_awaited()

    async def test_inactive_user_type_is_refused(self, user_service, unit_of_work, persisted, save_spy,
                                                 set_user_type_active):
        await set_user_type_active(AppConstants.CustomerUserTypeId, False)
        before = await _user_and_role_counts(persisted)

        with pytest.raises(BusinessRuleError, match="not active"):
            await user_service.create_user(unit_of_work, _user_request())

        assert await _user_and_role_counts(persisted) == before
        save_spy.assert_not_awaited()

    async def test_role_that_does_not_fit_the_user_type_is_refused_by_the_service_too(self, user_service,
                                                                                      unit_of_work, persisted,
                                                                                      save_spy):
        # A request that bypassed its own validation (model_construct) meets the same rule in the service.
        request = UserRequest.model_construct(last_name="Turing", first_name="Alan", email="example10@example.com",
                                              user_type_id=AppConstants.CustomerUserTypeId,
                                              role_id=AppConstants.AdminRoleId, password="Str0ng#Pass")

        with pytest.raises(BusinessRuleError, match="not a role a user of user type"):
            await user_service.create_user(unit_of_work, request)

        assert await persisted.count(User, User.Email == "example10@example.com") == 0
        save_spy.assert_not_awaited()

    async def test_password_is_stored_hashed(self, user_service, unit_of_work, persisted):
        user_id = await user_service.create_user(unit_of_work, _user_request())

        stored = await persisted.get(User, user_id)
        assert stored.Password != "Str0ng#Pass"
        assert verify_password("Str0ng#Pass", stored.Password)

    async def test_password_is_hashed_at_the_configured_cost(self, user_service, unit_of_work, persisted):
        # BCRYPT_ROUNDS is 4 in these tests (conftest.py); a bcrypt hash records its cost.
        user_id = await user_service.create_user(unit_of_work, _user_request())

        assert (await persisted.get(User, user_id)).Password.startswith("$2b$04$")

    async def test_password_is_hashed_without_blocking_the_event_loop(self, user_service, unit_of_work, persisted,
                                                                      monkeypatch):
        hashing = AsyncMock(return_value="hashed-off-the-event-loop")
        monkeypatch.setattr(user_service_module, "hash_password_async", hashing)

        user_id = await user_service.create_user(unit_of_work, _user_request())

        hashing.assert_awaited_once_with("Str0ng#Pass")
        assert (await persisted.get(User, user_id)).Password == "hashed-off-the-event-loop"

    async def test_email_in_use_is_a_conflict_and_nothing_is_saved(self, user_service, unit_of_work, persisted,
                                                                   save_spy):
        before = await _user_count(persisted)

        with pytest.raises(ConflictError) as exc_info:
            await user_service.create_user(unit_of_work, _user_request(email="example1@example.com"))

        assert exc_info.value.message == "The email address is already in use."  # without the address

        assert await _user_count(persisted) == before
        save_spy.assert_not_awaited()

    async def test_unknown_role_is_not_found(self, user_service, unit_of_work, persisted, save_spy,
                                             other_user_type):
        # A user type without a role rule (AppConstants.UserTypeRoleIds) lets the request through to the service.
        user_type_id = await other_user_type()
        before = await _user_count(persisted)

        with pytest.raises(NotFoundError, match="Role with Id 99"):
            await user_service.create_user(unit_of_work, _user_request(user_type_id=user_type_id, role_id=99))

        assert await _user_count(persisted) == before
        save_spy.assert_not_awaited()

    async def test_email_taken_between_the_check_and_the_save_is_a_conflict(self, user_service, unit_of_work,
                                                                            persisted, monkeypatch):
        # Another operation registers the address after the check: the database's unique key refuses the save.
        monkeypatch.setattr(unit_of_work.users, "exists_async", AsyncMock(return_value=False))
        before = await _user_count(persisted)

        with pytest.raises(ConflictError, match="already in use") as exc_info:
            await user_service.create_user(unit_of_work, _user_request(email="example2@example.com"))

        assert type(exc_info.value.__cause__).__name__ == "IntegrityError"
        assert await _user_count(persisted) == before

    async def test_stage_new_user_stages_without_saving(self, user_service, unit_of_work, persisted, save_spy):
        before = await _user_count(persisted)

        user = await user_service.stage_new_user(unit_of_work, _user_request())

        assert isinstance(user, User)
        assert isinstance(user.user_type, UserType) and isinstance(user.user_role, UserRole)
        assert (user.user_type.Name, user.user_role.role.Name) == ("Customer", "Customer")
        assert isinstance(user.user_role.role, Role)
        assert verify_password("Str0ng#Pass", user.Password)
        assert await _user_count(persisted) == before
        save_spy.assert_not_awaited()

        await unit_of_work.save_changes_async()  # the caller saves

        assert (await persisted.get(User, user.Id)).Email == "example10@example.com"
        assert await _role_of(persisted, user.Id) == [AppConstants.CustomerRoleId]


# ---------------------------------------------------------------------------
# toggle_user_active_status
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestToggleActiveStatus:
    async def test_deactivates_an_active_user(self, user_service, unit_of_work, persisted, bank, save_spy):
        assert await user_service.toggle_user_active_status(unit_of_work, bank.user_ids["Ben"]) is False

        assert (await persisted.get(User, bank.user_ids["Ben"])).Active is False
        save_spy.assert_awaited_once()

    async def test_activates_an_inactive_user(self, user_service, unit_of_work, persisted, bank):
        await user_service.toggle_user_active_status(unit_of_work, bank.user_ids["Ben"])

        assert await user_service.toggle_user_active_status(unit_of_work, bank.user_ids["Ben"]) is True
        assert (await persisted.get(User, bank.user_ids["Ben"])).Active is True

    async def test_missing_user_is_not_found(self, user_service, unit_of_work, save_spy):
        with pytest.raises(NotFoundError):
            await user_service.toggle_user_active_status(unit_of_work, MISSING_USER_ID)

        save_spy.assert_not_awaited()


# ---------------------------------------------------------------------------
# update_user / stage_user_update
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestUpdateUser:
    async def test_updates_the_names_and_email(self, user_service, unit_of_work, persisted, bank, save_spy):
        response = await user_service.update_user(unit_of_work, bank.user_ids["Ben"], _update_request())

        stored = await persisted.get(User, bank.user_ids["Ben"])
        assert (stored.LastName, stored.FirstName, stored.Email) == ("Turing", "Alan", "example8@example.com")
        assert isinstance(response, UserResponse)
        assert (response.user_id, response.email, response.role_name) == (bank.user_ids["Ben"],
                                                                          "example8@example.com", "Customer")
        assert (response.user_type_id, response.user_type, response.role_id) == \
            (AppConstants.CustomerUserTypeId, "Customer", AppConstants.CustomerRoleId)
        save_spy.assert_awaited_once()

    async def test_keeping_the_own_email_is_allowed(self, user_service, unit_of_work, persisted, bank):
        await user_service.update_user(unit_of_work, bank.user_ids["Ben"], _update_request(email="example2@example.com"))

        assert (await persisted.get(User, bank.user_ids["Ben"])).LastName == "Turing"

    async def test_email_of_another_user_is_a_conflict_and_nothing_changes(self, user_service, unit_of_work,
                                                                           persisted, bank, save_spy):
        with pytest.raises(ConflictError):
            await user_service.update_user(unit_of_work, bank.user_ids["Ben"],
                                           _update_request(email="example1@example.com"))

        stored = await persisted.get(User, bank.user_ids["Ben"])
        assert (stored.LastName, stored.Email) == ("Okafor", "example2@example.com")
        save_spy.assert_not_awaited()

    async def test_missing_user_is_not_found(self, user_service, unit_of_work):
        with pytest.raises(NotFoundError):
            await user_service.update_user(unit_of_work, MISSING_USER_ID, _update_request())

    async def test_stage_user_update_stages_without_saving(self, user_service, unit_of_work, persisted, bank,
                                                           save_spy):
        user = await unit_of_work.users.get_by_id_async(bank.user_ids["Ben"])

        staged = await user_service.stage_user_update(unit_of_work, user, _update_request())

        assert staged is user and user.Email == "example8@example.com"
        assert (await persisted.get(User, bank.user_ids["Ben"])).Email == "example2@example.com"
        save_spy.assert_not_awaited()


# ---------------------------------------------------------------------------
# change_user_role
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestChangeUserRole:
    @pytest.mark.parametrize("role_id, role_name", [(AppConstants.AdminRoleId, "Admin"),
                                                    (AppConstants.SuperAdminRoleId, "SuperAdmin"),
                                                    (AppConstants.StaffRoleId, "Staff")])
    async def test_staff_member_gets_another_staff_role(self, user_service, unit_of_work, persisted, bank, save_spy,
                                                        role_id, role_name):
        response = await user_service.change_user_role(unit_of_work, UserRoleRequest(user_id=bank.user_ids["Dee"],
                                                                                     role_id=role_id))

        assert (response.user_id, response.role_id, response.role_name, response.user_type) == \
            (bank.user_ids["Dee"], role_id, role_name, "Staff")
        assert await _role_of(persisted, bank.user_ids["Dee"]) == [role_id]  # still one role
        assert (await persisted.get(UserRole, bank.user_role_ids["Dee"])).RoleId == role_id  # the same row
        save_spy.assert_awaited_once()

    @pytest.mark.parametrize("role_id", [AppConstants.StaffRoleId, AppConstants.AdminRoleId,
                                         AppConstants.SuperAdminRoleId])
    async def test_customer_cannot_get_a_staff_role(self, user_service, unit_of_work, persisted, bank, save_spy,
                                                    role_id):
        with pytest.raises(BusinessRuleError, match="not a role a user of user type"):
            await user_service.change_user_role(unit_of_work, UserRoleRequest(user_id=bank.user_ids["Ada"],
                                                                              role_id=role_id))

        assert await _role_of(persisted, bank.user_ids["Ada"]) == [AppConstants.CustomerRoleId]
        save_spy.assert_not_awaited()

    async def test_staff_member_cannot_get_the_customer_role(self, user_service, unit_of_work, persisted, bank):
        with pytest.raises(BusinessRuleError):
            await user_service.change_user_role(unit_of_work, UserRoleRequest(user_id=bank.user_ids["Dee"],
                                                                              role_id=AppConstants.CustomerRoleId))

        assert await _role_of(persisted, bank.user_ids["Dee"]) == [AppConstants.StaffRoleId]

    async def test_user_without_a_role_gets_one(self, user_service, unit_of_work, persisted, bank, session_factory):
        async with UnitOfWork(session_factory) as other:
            await other.user_roles.delete_by_id_async(bank.user_role_ids["Dee"])

        response = await user_service.change_user_role(unit_of_work, UserRoleRequest(
            user_id=bank.user_ids["Dee"], role_id=AppConstants.AdminRoleId))

        assert response.role_name == "Admin"
        assert await _role_of(persisted, bank.user_ids["Dee"]) == [AppConstants.AdminRoleId]

    @pytest.mark.parametrize("missing", ["user", "role"])
    async def test_missing_user_or_role_is_not_found(self, user_service, unit_of_work, persisted, bank, missing,
                                                     save_spy):
        user_id = MISSING_USER_ID if missing == "user" else bank.user_ids["Dee"]
        role_id = 99 if missing == "role" else AppConstants.AdminRoleId

        with pytest.raises(NotFoundError):
            await user_service.change_user_role(unit_of_work, UserRoleRequest(user_id=user_id, role_id=role_id))

        assert await _role_of(persisted, bank.user_ids["Dee"]) == [AppConstants.StaffRoleId]
        save_spy.assert_not_awaited()


# ---------------------------------------------------------------------------
# delete_user / ensure_user_can_be_deleted / stage_user_deletion
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestDeleteUser:
    async def test_deletes_a_user_without_records_accounts_or_transactions(self, user_service, unit_of_work,
                                                                          persisted, created_user_id, save_spy):
        user_id = await created_user_id()

        await user_service.delete_user(unit_of_work, user_id)

        assert await persisted.get(User, user_id) is None
        save_spy.assert_awaited_once()

    async def test_user_is_deleted_with_its_role_and_claims(self, user_service, unit_of_work, persisted,
                                                           created_user_id, save_spy):
        user_id = await created_user_id()
        await unit_of_work.user_claims.add_range_async([
            UserClaim(UserId=user_id, ClaimType="endpoint", ClaimValue="GET /api/accounts"),
            UserClaim(UserId=user_id, ClaimType="endpoint", ClaimValue="GET /api/transactions"),
        ])
        save_spy.reset_mock()

        await user_service.delete_user(unit_of_work, user_id)

        assert await persisted.get(User, user_id) is None
        assert await persisted.count(UserRole, UserRole.UserId == user_id) == 0
        assert await persisted.count(UserClaim, UserClaim.UserId == user_id) == 0
        save_spy.assert_awaited_once()

    async def test_failed_delete_keeps_the_user_its_role_and_its_claims(self, user_service, unit_of_work, persisted,
                                                                        created_user_id, failing_trigger):
        user_id = await created_user_id()
        await unit_of_work.user_claims.add_single_async(UserClaim(UserId=user_id, ClaimType="endpoint",
                                                                  ClaimValue="GET /api/accounts"))
        await failing_trigger("BEFORE DELETE ON Users")

        with pytest.raises(PersistenceError):
            await user_service.delete_user(unit_of_work, user_id)

        assert await persisted.get(User, user_id) is not None
        assert await persisted.count(UserRole, UserRole.UserId == user_id) == 1
        assert await persisted.count(UserClaim, UserClaim.UserId == user_id) == 1

    async def test_other_users_keep_their_roles_and_claims(self, user_service, unit_of_work, persisted, bank,
                                                           created_user_id):
        user_id = await created_user_id()
        await unit_of_work.user_claims.add_single_async(UserClaim(UserId=bank.user_ids["Dee"], ClaimType="endpoint",
                                                                  ClaimValue="GET /api/accounts"))

        await user_service.delete_user(unit_of_work, user_id)

        assert await persisted.count(UserRole) == len(bank.user_ids)
        assert await persisted.count(UserClaim, UserClaim.UserId == bank.user_ids["Dee"]) == 1

    async def test_stage_user_deletion_stages_without_saving(self, user_service, unit_of_work, persisted,
                                                             created_user_id, save_spy):
        user_id = await created_user_id()
        user = await unit_of_work.users.get_by_id_async(user_id)

        await user_service.stage_user_deletion(unit_of_work, user)

        assert await persisted.get(User, user_id) is not None
        save_spy.assert_not_awaited()
        await unit_of_work.save_changes_async()  # the caller saves
        assert await persisted.get(User, user_id) is None
        assert await persisted.count(UserRole, UserRole.UserId == user_id) == 0

    @pytest.mark.parametrize("name, record", [("Ada", "customer"), ("Dee", "staff")])
    async def test_user_with_a_customer_or_staff_record_is_restricted(self, user_service, unit_of_work, persisted,
                                                                      bank, name, record, save_spy):
        with pytest.raises(DeleteRestrictedError, match="staff or customer record"):
            await user_service.delete_user(unit_of_work, bank.user_ids[name])

        assert await persisted.get(User, bank.user_ids[name]) is not None
        save_spy.assert_not_awaited()

    async def test_user_with_accounts_is_restricted(self, user_service, unit_of_work, persisted, bank,
                                                    created_user_id):
        user_id = await created_user_id()
        await unit_of_work.accounts.add_single_async(Account(UserId=user_id,
                                                             AccountTypeId=bank.account_type_ids["Savings"],
                                                             AccountNumber="2690000001"))

        with pytest.raises(DeleteRestrictedError, match="has accounts"):
            await user_service.delete_user(unit_of_work, user_id)

        assert await persisted.get(User, user_id) is not None

    async def test_user_who_sent_money_is_restricted(self, user_service, unit_of_work, persisted,
                                                     created_user_id, add_transaction):
        user_id = await created_user_id()
        await add_transaction("2600000001", sender=user_id)

        with pytest.raises(DeleteRestrictedError, match="has transactions"):
            await user_service.delete_user(unit_of_work, user_id)

        assert await persisted.get(User, user_id) is not None

    async def test_missing_user_is_not_found(self, user_service, unit_of_work):
        with pytest.raises(NotFoundError):
            await user_service.delete_user(unit_of_work, MISSING_USER_ID)

    @pytest.mark.parametrize("name", ["Ada", "Ben", "Dee"])
    async def test_owner_of_accounts_cannot_be_deleted(self, user_service, unit_of_work, bank, name):
        with pytest.raises(DeleteRestrictedError):
            await user_service.ensure_user_can_be_deleted(unit_of_work, bank.user_ids[name])

    async def test_user_without_accounts_or_transactions_can_be_deleted(self, user_service, unit_of_work,
                                                                        created_user_id, persisted):
        user_id = await created_user_id()

        assert await user_service.ensure_user_can_be_deleted(unit_of_work, user_id) is None
        assert await persisted.count(User, User.Id == user_id) == 1
