"""UserService (Services/Implementations/user_service.py), run through a unit of work on the SQLite test database.

The `bank` rows (tests/unit/Data/conftest.py): customers Ada, Ben and Cy (customer user type, customer role) and staff
member Dee (staff user type, staff role), each with accounts; Ada's and Ben's savings accounts have a deposit. The
`partner` fixture adds a user type without a staff or customer record, whose users create_user() creates. Changing a
user's role is tested with the role and claim service (test_role_and_claim_service.py).
"""
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import select

from Data.Implementations.unit_of_work import UnitOfWork
from Infrastructure.security import verify_password
from Models.Constants.app_constants import AppConstants
from Models.Dtos.Request.user_update_request import UserUpdateRequest
from Models.Dtos.Request.user_create_request import UserCreateRequest
from Models.Dtos.Response.user_response import UserResponse
from Models.Entities import Account, Customer, Role, Staff, User, UserClaim, UserRole, UserType
from Services.Exceptions.domain_exceptions import (BusinessRuleError, ConflictError, DeleteRestrictedError,
                                                   NotFoundError, PersistenceError)
from Services.Implementations import user_service as user_service_module
from Services.Implementations.user_service import UserService
from Services.Interfaces.i_role_and_claim_service import IRoleAndClaimService
from Services.Interfaces.i_user_service import IUserService
from tests.unit.Services.conftest import SERVICE_TEST_MARKS
from tests.unit.Services.service_contract import assert_implements, assert_takes_the_unit_of_work_first, operations

pytestmark = SERVICE_TEST_MARKS

MISSING_USER_ID = uuid.UUID(int=404)


def _user_request(email="example10@example.com", user_type_id=AppConstants.CustomerUserTypeId,
                  role_id=AppConstants.CustomerRoleId, claims=()):
    return UserCreateRequest(last_name="Turing", first_name="Alan", email=email, user_type_id=user_type_id,
                             role_id=role_id, password="Str0ng#Pass", claims=list(claims))


def _partner_request(partner, email="example10@example.com", role_id=None, claims=()):
    """A user of the Partner user type (no staff or customer record), with the partner role unless another is given."""
    return _user_request(email=email, user_type_id=partner.user_type_id,
                         role_id=partner.role_id if role_id is None else role_id, claims=claims)


def _update_request(email="example8@example.com"):
    return UserUpdateRequest(last_name="Turing", first_name="Alan", email=email)


async def _user_count(persisted):
    return await persisted.count(User)


async def _user_and_role_counts(persisted):
    return await persisted.count(User), await persisted.count(UserRole)


async def _role_of(persisted, user_id):
    """The RoleId of every UserRoles row of the user (a user has one)."""
    return [user_role.RoleId for user_role in await persisted.all(select(UserRole).where(UserRole.UserId == user_id))]


async def _claims_of(persisted, user_id):
    """(type, value) of the user's own claims, sorted."""
    claims = await persisted.all(select(UserClaim).where(UserClaim.UserId == user_id))
    return sorted((claim.ClaimType, claim.ClaimValue) for claim in claims)


@pytest.fixture
def created_user_id(user_service, session_factory, partner):
    """Create a user with no staff or customer record, accounts or transactions - of the Partner user type, with the
    partner role - in a unit of work of its own."""

    async def _created_user_id(email="example11@example.com"):
        async with UnitOfWork(session_factory) as unit_of_work:
            return await user_service.create_user(unit_of_work, _partner_request(partner, email=email))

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
# create_user: users of a user type without a record of its own (the Partner user type)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestCreateUser:
    async def test_creates_the_user_with_its_role_in_one_save(self, user_service, unit_of_work, persisted, partner,
                                                              save_spy):
        user_id = await user_service.create_user(unit_of_work, _partner_request(partner))

        stored = await persisted.get(User, user_id)
        assert isinstance(user_id, uuid.UUID)
        assert (stored.LastName, stored.FirstName, stored.Email, stored.UserTypeId, stored.Active) == \
            ("Turing", "Alan", "example10@example.com", partner.user_type_id, True)
        assert await _role_of(persisted, user_id) == [partner.role_id]
        save_spy.assert_awaited_once()

    async def test_claims_of_the_request_are_created_with_the_user(self, user_service, unit_of_work, persisted,
                                                                   partner, save_spy):
        user_id = await user_service.create_user(unit_of_work, _partner_request(partner, claims=[
            {"claim_type": "Endpoint", "claim_value": "get /API/Offers/"},
            {"claim_type": "endpoint", "claim_value": "POST /api/offers"}]))

        assert await _claims_of(persisted, user_id) == [("endpoint", "GET /api/offers"),
                                                        ("endpoint", "POST /api/offers")]
        save_spy.assert_awaited_once()  # the user, its role and its claims: one save

    @pytest.mark.parametrize("user_type_id, role_id, record", [
        (AppConstants.StaffUserTypeId, AppConstants.StaffRoleId, "staff"),
        (AppConstants.CustomerUserTypeId, AppConstants.CustomerRoleId, "customer"),
    ], ids=["staff", "customer"])
    async def test_staff_members_and_customers_are_not_created_here(self, user_service, unit_of_work, persisted,
                                                                    save_spy, user_type_id, role_id, record):
        # They need their staff or customer record: the staff and customer services create them.
        before = await _user_and_role_counts(persisted)

        with pytest.raises(BusinessRuleError, match=f"created with its {record} record"):
            await user_service.create_user(unit_of_work, _user_request(user_type_id=user_type_id, role_id=role_id))

        assert await _user_and_role_counts(persisted) == before
        save_spy.assert_not_awaited()

    async def test_user_role_and_claims_are_saved_all_or_nothing(self, user_service, unit_of_work, persisted, partner,
                                                                 failing_trigger):
        await failing_trigger("BEFORE INSERT ON UserClaims")
        before = await _user_and_role_counts(persisted)

        with pytest.raises(PersistenceError):
            await user_service.create_user(unit_of_work, _partner_request(partner, claims=[
                {"claim_type": "endpoint", "claim_value": "GET /api/offers"}]))

        assert await _user_and_role_counts(persisted) == before
        assert await persisted.count(User, User.Email == "example10@example.com") == 0

    async def test_failed_role_insert_creates_no_user(self, user_service, unit_of_work, persisted, partner,
                                                      failing_trigger):
        await failing_trigger("BEFORE INSERT ON UserRoles")
        before = await _user_and_role_counts(persisted)

        with pytest.raises(PersistenceError):
            await user_service.create_user(unit_of_work, _partner_request(partner))

        assert await _user_and_role_counts(persisted) == before

    async def test_unknown_user_type_is_not_found(self, user_service, unit_of_work, persisted, save_spy):
        before = await _user_and_role_counts(persisted)

        with pytest.raises(NotFoundError, match="User type with Id 99"):
            await user_service.create_user(unit_of_work, _user_request(user_type_id=99, role_id=1))

        assert await _user_and_role_counts(persisted) == before
        save_spy.assert_not_awaited()

    async def test_inactive_user_type_is_refused(self, user_service, unit_of_work, persisted, save_spy, partner,
                                                 set_user_type_active):
        await set_user_type_active(partner.user_type_id, False)

        with pytest.raises(BusinessRuleError, match="not active"):
            await user_service.create_user(unit_of_work, _partner_request(partner))

        assert await persisted.count(User, User.Email == "example10@example.com") == 0
        save_spy.assert_not_awaited()

    async def test_unknown_role_is_not_found(self, user_service, unit_of_work, persisted, save_spy, partner):
        with pytest.raises(NotFoundError, match="Role with Id 99"):
            await user_service.create_user(unit_of_work, _partner_request(partner, role_id=99))

        assert await persisted.count(User, User.Email == "example10@example.com") == 0
        save_spy.assert_not_awaited()

    async def test_inactive_role_is_refused(self, user_service, unit_of_work, persisted, save_spy, partner):
        # A user is only ever given an active role.
        with pytest.raises(BusinessRuleError, match="is not active; it cannot be given to users"):
            await user_service.create_user(unit_of_work, _partner_request(partner, role_id=partner.inactive_role_id))

        assert await persisted.count(User, User.Email == "example10@example.com") == 0
        save_spy.assert_not_awaited()

    @pytest.mark.parametrize("role_id", [AppConstants.CustomerRoleId, AppConstants.AdminRoleId],
                             ids=["customer-role", "admin-role"])
    async def test_role_of_another_user_type_is_refused(self, user_service, unit_of_work, persisted, save_spy,
                                                        partner, role_id):
        # The request only validates the identifiers; the role's user type (Roles.UserTypeId) is checked here.
        with pytest.raises(BusinessRuleError, match="not a role a user of user type"):
            await user_service.create_user(unit_of_work, _partner_request(partner, role_id=role_id))

        assert await persisted.count(User, User.Email == "example10@example.com") == 0
        save_spy.assert_not_awaited()

    async def test_role_added_later_can_be_given_to_users_of_its_user_type(self, user_service, unit_of_work,
                                                                           persisted, partner, session_factory):
        async with session_factory() as session:
            role = Role(Code="PARTNER_LEAD", Name="Partner Lead", UserTypeId=partner.user_type_id)
            session.add(role)
            await session.commit()

        user_id = await user_service.create_user(unit_of_work, _partner_request(partner, role_id=role.Id))

        assert await _role_of(persisted, user_id) == [role.Id]

    async def test_password_is_stored_hashed(self, user_service, unit_of_work, persisted, partner):
        user_id = await user_service.create_user(unit_of_work, _partner_request(partner))

        stored = await persisted.get(User, user_id)
        assert stored.Password != "Str0ng#Pass"
        assert verify_password("Str0ng#Pass", stored.Password)

    async def test_password_is_hashed_at_the_configured_cost(self, user_service, unit_of_work, persisted, partner):
        # BCRYPT_ROUNDS is 4 in these tests (conftest.py); a bcrypt hash records its cost.
        user_id = await user_service.create_user(unit_of_work, _partner_request(partner))

        assert (await persisted.get(User, user_id)).Password.startswith("$2b$04$")

    async def test_password_is_hashed_without_blocking_the_event_loop(self, user_service, unit_of_work, persisted,
                                                                      partner, monkeypatch):
        hashing = AsyncMock(return_value="hashed-off-the-event-loop")
        monkeypatch.setattr(user_service_module, "hash_password_async", hashing)

        user_id = await user_service.create_user(unit_of_work, _partner_request(partner))

        hashing.assert_awaited_once_with("Str0ng#Pass")
        assert (await persisted.get(User, user_id)).Password == "hashed-off-the-event-loop"

    async def test_refused_request_is_not_hashed(self, user_service, unit_of_work, partner, monkeypatch):
        # Hashing is slow on purpose: it only happens once every check has passed.
        hashing = AsyncMock(return_value="hash")
        monkeypatch.setattr(user_service_module, "hash_password_async", hashing)

        with pytest.raises(BusinessRuleError):
            await user_service.create_user(unit_of_work, _partner_request(partner, role_id=partner.inactive_role_id))

        hashing.assert_not_awaited()

    async def test_email_in_use_is_a_conflict_and_nothing_is_saved(self, user_service, unit_of_work, persisted,
                                                                   partner, save_spy):
        before = await _user_count(persisted)

        with pytest.raises(ConflictError) as exc_info:
            await user_service.create_user(unit_of_work, _partner_request(partner, email="example1@example.com"))

        assert exc_info.value.message == "The email address is already in use."  # without the address
        assert await _user_count(persisted) == before
        save_spy.assert_not_awaited()

    async def test_email_taken_between_the_check_and_the_save_is_a_conflict(self, user_service, unit_of_work,
                                                                            persisted, partner, monkeypatch):
        # Another operation registers the address after the check: the database's unique key refuses the save.
        monkeypatch.setattr(unit_of_work.users, "exists_async", AsyncMock(return_value=False))
        before = await _user_count(persisted)

        with pytest.raises(ConflictError, match="already in use") as exc_info:
            await user_service.create_user(unit_of_work, _partner_request(partner, email="example2@example.com"))

        assert type(exc_info.value.__cause__).__name__ == "IntegrityError"
        assert await _user_count(persisted) == before


# ---------------------------------------------------------------------------
# stage_new_user: the one way users are created (the staff and customer services call it with their record)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestStageNewUser:
    async def test_whole_user_is_built_through_its_navigations_and_only_the_user_is_staged(
            self, user_service, unit_of_work, persisted, save_spy, monkeypatch):
        staged = {name: MagicMock(wraps=getattr(unit_of_work, name).add_single)
                  for name in ("users", "user_roles", "user_claims", "staff", "customers")}
        for name, spy in staged.items():
            monkeypatch.setattr(getattr(unit_of_work, name), "add_single", spy)
        staff = Staff(Position="Manager")

        user = await user_service.stage_new_user(unit_of_work, _user_request(
            user_type_id=AppConstants.StaffUserTypeId, role_id=AppConstants.AdminRoleId,
            claims=[{"claim_type": "endpoint", "claim_value": "DELETE /api/users"}]), staff)

        # the record, the role and the claims hang off the user's navigations ...
        assert (user.staff, user.user_role.role.Id, [claim.ClaimValue for claim in user.claims]) == \
            (staff, AppConstants.AdminRoleId, ["DELETE /api/users"])
        assert isinstance(user.user_type, UserType) and user.user_role.UserTypeId == AppConstants.StaffUserTypeId
        # ... and the user is the only thing staged
        staged["users"].assert_called_once_with(user)
        for name in ("user_roles", "user_claims", "staff", "customers"):
            staged[name].assert_not_called()
        save_spy.assert_not_awaited()

        await unit_of_work.save_changes_async()  # one save (the caller's) writes every row

        assert (await persisted.get(Staff, staff.Id)).UserId == user.Id
        assert await _role_of(persisted, user.Id) == [AppConstants.AdminRoleId]
        assert await _claims_of(persisted, user.Id) == [("endpoint", "DELETE /api/users")]
        assert verify_password("Str0ng#Pass", (await persisted.get(User, user.Id)).Password)

    @pytest.mark.parametrize("user_type_id, role_id, record, message", [
        (AppConstants.StaffUserTypeId, AppConstants.StaffRoleId, None, "created with its staff record"),
        (AppConstants.StaffUserTypeId, AppConstants.StaffRoleId, "customer", "created with its staff record"),
        (AppConstants.CustomerUserTypeId, AppConstants.CustomerRoleId, None, "created with its customer record"),
        (AppConstants.CustomerUserTypeId, AppConstants.CustomerRoleId, "staff", "created with its customer record"),
        (AppConstants.StaffUserTypeId, AppConstants.StaffRoleId, "saved-staff", "must be new"),
    ], ids=["staff-without-record", "staff-with-customer-record", "customer-without-record",
            "customer-with-staff-record", "record-of-another-user"])
    async def test_user_type_decides_the_record_the_user_is_created_with(self, user_service, unit_of_work, save_spy,
                                                                         user_type_id, role_id, record, message):
        records = {None: None, "staff": Staff(Position="Teller"), "customer": Customer(Address="1 Main Street"),
                   "saved-staff": Staff(Id=uuid.uuid4(), Position="Teller")}

        with pytest.raises(BusinessRuleError, match=message):
            await user_service.stage_new_user(unit_of_work, _user_request(user_type_id=user_type_id, role_id=role_id),
                                              records[record])

        save_spy.assert_not_awaited()

    async def test_user_type_without_a_record_refuses_one(self, user_service, unit_of_work, partner):
        with pytest.raises(BusinessRuleError, match="has no staff record"):
            await user_service.stage_new_user(unit_of_work, _partner_request(partner), Staff(Position="Teller"))

    async def test_role_and_claims_come_from_the_role_and_claim_service(self, mock_unit_of_work):
        # Dependency injection: the user service asks the role and claim service for the role and the claims.
        role_and_claim_service = MagicMock(spec=IRoleAndClaimService)
        mock_unit_of_work.user_types.get_by_id_async.return_value = UserType(Id=AppConstants.StaffUserTypeId,
                                                                             Active=True)
        mock_unit_of_work.users.exists_async.return_value = False
        request = _user_request(user_type_id=AppConstants.StaffUserTypeId, role_id=AppConstants.AdminRoleId,
                                claims=[{"claim_type": "endpoint", "claim_value": "GET /api/staff"}])

        user = await UserService(role_and_claim_service).stage_new_user(mock_unit_of_work, request,
                                                                        Staff(Position="Teller"))

        role_and_claim_service.stage_user_in_role.assert_awaited_once_with(mock_unit_of_work, user,
                                                                           AppConstants.AdminRoleId)
        role_and_claim_service.stage_user_claims.assert_awaited_once_with(mock_unit_of_work, user, request.claims)
        mock_unit_of_work.users.add_single.assert_called_once_with(user)

    async def test_nothing_is_staged_when_the_role_is_refused(self, mock_unit_of_work, monkeypatch):
        role_and_claim_service = MagicMock(spec=IRoleAndClaimService)
        role_and_claim_service.stage_user_in_role.side_effect = BusinessRuleError("Role 9 is not active")
        mock_unit_of_work.user_types.get_by_id_async.return_value = UserType(Id=AppConstants.StaffUserTypeId,
                                                                             Active=True)
        mock_unit_of_work.users.exists_async.return_value = False
        hashing = AsyncMock(return_value="hash")
        monkeypatch.setattr(user_service_module, "hash_password_async", hashing)

        with pytest.raises(BusinessRuleError):
            await UserService(role_and_claim_service).stage_new_user(
                mock_unit_of_work, _user_request(user_type_id=AppConstants.StaffUserTypeId, role_id=9),
                Staff(Position="Teller"))

        mock_unit_of_work.users.add_single.assert_not_called()
        hashing.assert_not_awaited()

    async def test_stages_without_saving(self, user_service, unit_of_work, persisted, save_spy, partner):
        before = await _user_count(persisted)

        user = await user_service.stage_new_user(unit_of_work, _partner_request(partner))

        assert isinstance(user, User) and isinstance(user.user_role, UserRole)
        assert (user.user_type.Name, user.user_role.role.Name) == ("Partner", "Partner")
        assert await _user_count(persisted) == before
        save_spy.assert_not_awaited()

        await unit_of_work.save_changes_async()  # the caller saves

        assert (await persisted.get(User, user.Id)).Email == "example10@example.com"
        assert await _role_of(persisted, user.Id) == [partner.role_id]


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
