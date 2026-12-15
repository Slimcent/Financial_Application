"""StaffService (Services/Implementations/staff_service.py), run through a unit of work on the SQLite test database.

Dee is the only staff member of the `bank` rows (a teller of the staff user type with the staff role, who also owns
account 2600000005).
"""
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import select
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from Models.Constants.app_constants import AppConstants
from Models.Dtos.Request.staff_create_request import StaffCreateRequest
from Models.Dtos.Request.staff_update_request import StaffUpdateRequest
from Models.Dtos.Response.user_response import UserResponse
from Models.Entities import Customer, Role, Staff, User, UserClaim, UserRole, UserType
from Services.Exceptions.domain_exceptions import (BusinessRuleError, ConflictError, DeleteRestrictedError,
                                                   NotFoundError, PersistenceError)
from Services.Implementations.staff_service import StaffService
from Services.Interfaces.i_staff_service import IStaffService
from Services.Interfaces.i_user_service import IUserService
from tests.unit.Services.conftest import SERVICE_TEST_MARKS
from tests.unit.Services.service_contract import assert_implements, assert_takes_the_unit_of_work_first, operations

pytestmark = SERVICE_TEST_MARKS

MISSING_USER_ID = uuid.UUID(int=404)


def _create_request(email="example5@example.com", last_name="Hopper", role_id=AppConstants.StaffRoleId, claims=()):
    return StaffCreateRequest(last_name=last_name, first_name="Grace", email=email, position="Manager",
                              role_id=role_id, password="Str0ng#Pass", claims=list(claims))


def _update_request(email="example7@example.com"):
    return StaffUpdateRequest(last_name="Mensah-Ofori", first_name="Dee", email=email, position="Head Teller")


async def _staff_and_user_counts(persisted):
    return await persisted.count(Staff), await persisted.count(User), await persisted.count(UserRole)


async def _roles_of(persisted, user_id):
    return [user_role.RoleId for user_role in await persisted.all(select(UserRole).where(UserRole.UserId == user_id))]


# ---------------------------------------------------------------------------
# Contract and dependency injection
# ---------------------------------------------------------------------------

def test_implements_its_interface():
    assert_implements(StaffService, IStaffService)


@pytest.mark.parametrize("name", operations(IStaffService))
def test_every_operation_takes_the_callers_unit_of_work(name):
    assert_takes_the_unit_of_work_first(StaffService, IStaffService, name)


def test_user_service_is_injected():
    user_service = MagicMock(spec=IUserService)

    assert StaffService(user_service).user_service is user_service


@pytest.mark.asyncio
class TestDependencies:
    """The staff service works through the injected user service and the caller's unit of work (mocks)."""

    async def test_create_staff_creates_the_user_with_its_staff_record_through_the_user_service(self,
                                                                                                 mock_unit_of_work):
        async def stage_new_user(unit_of_work, user_request, record):
            # What stage_new_user does: the record, the role and the user type hang off the new user.
            user = User(Id=uuid.UUID(int=1), UserTypeId=AppConstants.StaffUserTypeId,
                        user_type=UserType(Id=AppConstants.StaffUserTypeId, Name="Staff"))
            user.staff = record
            UserRole(user=user, role=Role(Id=AppConstants.AdminRoleId, Name="Admin"))
            return user

        user_service = MagicMock(spec=IUserService)
        user_service.stage_new_user = AsyncMock(side_effect=stage_new_user)
        request = _create_request(role_id=AppConstants.AdminRoleId,
                                  claims=[{"claim_type": "endpoint", "claim_value": "DELETE /api/staff"}])

        response = await StaffService(user_service).create_staff(mock_unit_of_work, request)

        unit_of_work, user_request, record = user_service.stage_new_user.await_args.args
        assert unit_of_work is mock_unit_of_work
        # the service sets the staff user type; the role and the claims are the request's
        assert (user_request.email, user_request.user_type_id, user_request.role_id, user_request.claims) == \
            ("example5@example.com", AppConstants.StaffUserTypeId, AppConstants.AdminRoleId, request.claims)
        # the staff record is new and goes with the user: the staff service stages nothing itself
        assert isinstance(record, Staff) and (record.Position, record.Id) == ("Manager", None)
        mock_unit_of_work.staff.add_single.assert_not_called()
        mock_unit_of_work.save_changes_async.assert_awaited_once()
        assert (response.user_id, response.user_type, response.role_name, response.position) == \
            (uuid.UUID(int=1), "Staff", "Admin", "Manager")

    async def test_delete_staff_stages_the_user_deletion_through_the_user_service(self, mock_unit_of_work):
        staff = Staff(Id=uuid.UUID(int=2), user=User(Id=uuid.UUID(int=1)))
        user_service = MagicMock(spec=IUserService)
        mock_unit_of_work.staff.get_single_async.return_value = staff

        await StaffService(user_service).delete_staff(mock_unit_of_work, staff.user.Id)

        user_service.ensure_user_can_be_deleted.assert_awaited_once_with(mock_unit_of_work, staff.user.Id)
        mock_unit_of_work.staff.delete_single.assert_called_once_with(staff)
        user_service.stage_user_deletion.assert_awaited_once_with(mock_unit_of_work, staff.user)
        mock_unit_of_work.save_changes_async.assert_awaited_once()

    async def test_nothing_is_saved_when_the_user_service_refuses(self, mock_unit_of_work):
        user_service = MagicMock(spec=IUserService)
        user_service.stage_new_user = AsyncMock(side_effect=ConflictError("email in use"))

        with pytest.raises(ConflictError):
            await StaffService(user_service).create_staff(mock_unit_of_work, _create_request())

        mock_unit_of_work.staff.add_single.assert_not_called()
        mock_unit_of_work.save_changes_async.assert_not_awaited()

    async def test_toggle_delegates_to_the_user_service(self, mock_unit_of_work):
        user_service = MagicMock(spec=IUserService)
        user_service.toggle_user_active_status = AsyncMock(return_value=False)
        mock_unit_of_work.staff.exists_async.return_value = True

        assert await StaffService(user_service).toggle_staff_active_status(mock_unit_of_work,
                                                                           MISSING_USER_ID) is False
        user_service.toggle_user_active_status.assert_awaited_once_with(mock_unit_of_work, MISSING_USER_ID)


# ---------------------------------------------------------------------------
# create_staff
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestCreateStaff:
    async def test_creates_the_user_and_the_staff_record_together(self, staff_service, unit_of_work, persisted,
                                                                  save_spy):
        response = await staff_service.create_staff(unit_of_work, _create_request())

        staff = await persisted.get(Staff, response.staff_id)
        user = await persisted.get(User, response.user_id)
        assert isinstance(response, UserResponse)
        assert (staff.UserId, staff.Position, staff.UserTypeId) == (user.Id, "Manager", AppConstants.StaffUserTypeId)
        assert (user.Email, user.UserTypeId, user.Active) == ("example5@example.com", AppConstants.StaffUserTypeId,
                                                              True)
        assert await _roles_of(persisted, user.Id) == [AppConstants.StaffRoleId]
        assert (response.user_type_id, response.user_type, response.role_id, response.role_name, response.position,
                response.active) == (AppConstants.StaffUserTypeId, "Staff", AppConstants.StaffRoleId, "Staff",
                                     "Manager", True)
        assert response.customer_id is None and response.created_at is not None
        save_spy.assert_awaited_once()  # one transaction for the user, its role and the staff record

    @pytest.mark.parametrize("role_id, role_name", [(AppConstants.StaffRoleId, "Staff"),
                                                    (AppConstants.AdminRoleId, "Admin"),
                                                    (AppConstants.SuperAdminRoleId, "SuperAdmin")])
    async def test_staff_member_gets_the_selected_role(self, staff_service, unit_of_work, persisted, role_id,
                                                       role_name):
        response = await staff_service.create_staff(unit_of_work, _create_request(role_id=role_id))

        assert (response.role_id, response.role_name, response.user_type) == (role_id, role_name, "Staff")
        assert await _roles_of(persisted, response.user_id) == [role_id]

    async def test_role_added_later_for_the_staff_user_type_can_be_given(self, staff_service, unit_of_work,
                                                                        persisted, new_role):
        # Which roles a staff member can have is data (Roles.UserTypeId), not a list in the code.
        auditor = await unit_of_work.roles.add_single_async(new_role(name="Auditor", code="AUDITOR"))

        response = await staff_service.create_staff(unit_of_work, _create_request(role_id=auditor.Id))

        assert (response.role_id, response.role_name, response.user_type_id) == \
            (auditor.Id, "Auditor", AppConstants.StaffUserTypeId)
        assert await _roles_of(persisted, response.user_id) == [auditor.Id]

    @pytest.mark.parametrize("role", ["seeded", "added-later"])
    async def test_role_of_the_customer_user_type_is_refused(self, staff_service, unit_of_work, persisted, new_role,
                                                             save_spy, role):
        role_id = AppConstants.CustomerRoleId if role == "seeded" else \
            (await unit_of_work.roles.add_single_async(new_role(user_type="Customer"))).Id
        before = await _staff_and_user_counts(persisted)

        with pytest.raises(BusinessRuleError, match="not a role a user of user type"):
            await staff_service.create_staff(unit_of_work, _create_request(role_id=role_id))

        assert await _staff_and_user_counts(persisted) == before
        save_spy.assert_not_awaited()

    async def test_missing_role_is_not_found(self, staff_service, unit_of_work, persisted, save_spy):
        with pytest.raises(NotFoundError, match="Role with Id 99"):
            await staff_service.create_staff(unit_of_work, _create_request(role_id=99))

        save_spy.assert_not_awaited()

    async def test_staff_member_cannot_be_created_without_a_role(self):
        # Every user has a role from the start: the request requires one.
        with pytest.raises(ValidationError, match="role_id"):
            StaffCreateRequest(last_name="Hopper", first_name="Grace", email="example5@example.com",
                               position="Manager", password="Str0ng#Pass")

    @pytest.mark.parametrize("role", ["seeded", "added-later"])
    async def test_inactive_role_is_refused(self, staff_service, unit_of_work, persisted, save_spy, new_role,
                                            set_role_active, role):
        # Only an active role is given to a user. (Seeded roles are deactivated here directly in the database: the role
        # and claim service refuses to deactivate them.)
        if role == "seeded":
            role_id = AppConstants.AdminRoleId
        else:
            role_id = (await unit_of_work.roles.add_single_async(new_role(name="Auditor", code="AUDITOR"))).Id
        await set_role_active(role_id, False)
        before = await _staff_and_user_counts(persisted)

        with pytest.raises(BusinessRuleError, match="is not active; it cannot be given to users"):
            await staff_service.create_staff(unit_of_work, _create_request(role_id=role_id))

        assert await _staff_and_user_counts(persisted) == before
        save_spy.assert_not_awaited()

    async def test_staff_member_is_created_with_its_own_claims(self, staff_service, unit_of_work, persisted,
                                                              save_spy):
        response = await staff_service.create_staff(unit_of_work, _create_request(claims=[
            {"claim_type": "endpoint", "claim_value": "GET /api/staff"},
            {"claim_type": "Endpoint", "claim_value": "delete /API/staff/"}]))

        claims = await persisted.all(select(UserClaim).where(UserClaim.UserId == response.user_id))
        assert sorted((claim.ClaimType, claim.ClaimValue, claim.Active) for claim in claims) == \
            [("endpoint", "DELETE /api/staff", True), ("endpoint", "GET /api/staff", True)]
        save_spy.assert_awaited_once()  # the user, its role, its staff record and its claims: one save

    async def test_failed_claim_insert_creates_nothing(self, staff_service, unit_of_work, persisted,
                                                       failing_trigger):
        await failing_trigger("BEFORE INSERT ON UserClaims")
        before = await _staff_and_user_counts(persisted)

        with pytest.raises(PersistenceError):
            await staff_service.create_staff(unit_of_work, _create_request(claims=[
                {"claim_type": "endpoint", "claim_value": "GET /api/staff"}]))

        assert await _staff_and_user_counts(persisted) == before
        assert await persisted.count(User, User.Email == "example5@example.com") == 0

    async def test_failed_role_insert_creates_neither_user_nor_staff_record(self, staff_service, unit_of_work,
                                                                            persisted, failing_trigger):
        await failing_trigger("BEFORE INSERT ON UserRoles")
        before = await _staff_and_user_counts(persisted)

        with pytest.raises(PersistenceError):
            await staff_service.create_staff(unit_of_work, _create_request())

        assert await _staff_and_user_counts(persisted) == before

    async def test_email_in_use_creates_nothing(self, staff_service, unit_of_work, persisted, save_spy):
        before = await _staff_and_user_counts(persisted)

        with pytest.raises(ConflictError):
            await staff_service.create_staff(unit_of_work, _create_request(email="example4@example.com"))

        assert await _staff_and_user_counts(persisted) == before
        save_spy.assert_not_awaited()

    async def test_failed_save_leaves_no_user_without_a_staff_record(self, staff_service, unit_of_work, persisted,
                                                                     failing_trigger):
        await failing_trigger("BEFORE INSERT ON Staff")
        before = await _staff_and_user_counts(persisted)

        with pytest.raises(PersistenceError):
            await staff_service.create_staff(unit_of_work, _create_request())

        assert await _staff_and_user_counts(persisted) == before
        assert await persisted.count(User, User.Email == "example5@example.com") == 0

    async def test_email_taken_between_the_check_and_the_save_is_a_conflict(self, staff_service, unit_of_work,
                                                                            persisted, monkeypatch):
        monkeypatch.setattr(unit_of_work.users, "exists_async", AsyncMock(return_value=False))
        before = await _staff_and_user_counts(persisted)

        with pytest.raises(ConflictError, match="already in use"):
            await staff_service.create_staff(unit_of_work, _create_request(email="example1@example.com"))

        assert await _staff_and_user_counts(persisted) == before


# ---------------------------------------------------------------------------
# get_all_staff / get_staff_by_id
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestGetStaff:
    async def test_get_all_staff_returns_every_staff_member_sorted_by_name(self, staff_service, unit_of_work, bank):
        await staff_service.create_staff(unit_of_work, _create_request(email="example12@example.com", last_name="Abbott"))
        await staff_service.create_staff(unit_of_work, _create_request(email="example13@example.com", last_name="Zuse"))

        staff = await staff_service.get_all_staff(unit_of_work)

        assert [member.last_name for member in staff] == ["Abbott", "Mensah", "Zuse"]
        dee = staff[1]
        assert (dee.user_id, dee.position, dee.role_name, dee.email) == (bank.user_ids["Dee"], "Teller", "Staff",
                                                                          "example4@example.com")
        assert (dee.user_type_id, dee.user_type, dee.role_id) == (AppConstants.StaffUserTypeId, "Staff",
                                                                  AppConstants.StaffRoleId)

    async def test_get_all_staff_sorts_through_one_join_and_loads_users_separately(self, staff_service,
                                                                                    unit_of_work, sql_statements):
        await staff_service.get_all_staff(unit_of_work)

        selects = [statement for statement in sql_statements if statement.startswith("SELECT")]
        list_query, users_query = selects
        assert list_query.count("JOIN") == 1 and "JOIN Users ON" in list_query
        assert "ORDER BY Users.LastName, Users.FirstName" in list_query
        assert users_query.startswith("SELECT Users.Id") and "WHERE Users.Id IN (" in users_query

    async def test_get_staff_by_id(self, staff_service, unit_of_work, bank):
        response = await staff_service.get_staff_by_id(unit_of_work, bank.user_ids["Dee"])

        assert (response.first_name, response.last_name, response.position, response.role_name) == \
            ("Dee", "Mensah", "Teller", "Staff")
        assert (response.user_type_id, response.user_type) == (AppConstants.StaffUserTypeId, "Staff")
        assert response.staff_id is not None

    @pytest.mark.parametrize("user", ["customer", "missing"])
    async def test_user_who_is_not_staff_is_not_found(self, staff_service, unit_of_work, bank, user):
        user_id = bank.user_ids["Ada"] if user == "customer" else MISSING_USER_ID

        with pytest.raises(NotFoundError):
            await staff_service.get_staff_by_id(unit_of_work, user_id)


# ---------------------------------------------------------------------------
# toggle_staff_active_status
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestToggleStaffActiveStatus:
    async def test_toggles_the_staff_members_user(self, staff_service, unit_of_work, persisted, bank):
        assert await staff_service.toggle_staff_active_status(unit_of_work, bank.user_ids["Dee"]) is False

        assert (await persisted.get(User, bank.user_ids["Dee"])).Active is False

    async def test_customer_is_not_toggled_as_staff(self, staff_service, unit_of_work, persisted, bank, save_spy):
        with pytest.raises(NotFoundError):
            await staff_service.toggle_staff_active_status(unit_of_work, bank.user_ids["Ada"])

        assert (await persisted.get(User, bank.user_ids["Ada"])).Active is True
        save_spy.assert_not_awaited()


# ---------------------------------------------------------------------------
# update_staff
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestUpdateStaff:
    async def test_updates_the_position_and_the_user_together(self, staff_service, unit_of_work, persisted, bank,
                                                              save_spy):
        response = await staff_service.update_staff(unit_of_work, bank.user_ids["Dee"], _update_request())

        staff = (await persisted.all(select(Staff).where(Staff.UserId == bank.user_ids["Dee"])))[0]
        user = await persisted.get(User, bank.user_ids["Dee"])
        assert staff.Position == "Head Teller"
        assert (user.LastName, user.Email) == ("Mensah-Ofori", "example7@example.com")
        assert (response.position, response.last_name, response.role_name) == ("Head Teller", "Mensah-Ofori",
                                                                                "Staff")
        save_spy.assert_awaited_once()

    async def test_email_of_another_user_changes_nothing(self, staff_service, unit_of_work, persisted, bank):
        with pytest.raises(ConflictError):
            await staff_service.update_staff(unit_of_work, bank.user_ids["Dee"],
                                             _update_request(email="example1@example.com"))

        staff = (await persisted.all(select(Staff).where(Staff.UserId == bank.user_ids["Dee"])))[0]
        assert staff.Position == "Teller"
        assert (await persisted.get(User, bank.user_ids["Dee"])).LastName == "Mensah"

    async def test_failed_save_changes_neither_row(self, staff_service, unit_of_work, persisted, bank,
                                                   failing_trigger):
        await failing_trigger("BEFORE UPDATE ON Staff")

        with pytest.raises(PersistenceError):
            await staff_service.update_staff(unit_of_work, bank.user_ids["Dee"], _update_request())

        assert (await persisted.get(User, bank.user_ids["Dee"])).LastName == "Mensah"

    async def test_missing_staff_is_not_found(self, staff_service, unit_of_work, bank):
        with pytest.raises(NotFoundError):
            await staff_service.update_staff(unit_of_work, bank.user_ids["Ben"], _update_request())


# ---------------------------------------------------------------------------
# delete_staff
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestDeleteStaff:
    async def test_deletes_the_staff_record_its_user_and_the_users_role_and_claims(self, staff_service,
                                                                                   unit_of_work, persisted, save_spy):
        created = await staff_service.create_staff(unit_of_work, _create_request(role_id=AppConstants.AdminRoleId))
        await unit_of_work.user_claims.add_single_async(UserClaim(UserId=created.user_id, ClaimType="endpoint",
                                                                  ClaimValue="DELETE /api/staff"))
        save_spy.reset_mock()

        await staff_service.delete_staff(unit_of_work, created.user_id)

        assert await persisted.get(Staff, created.staff_id) is None
        assert await persisted.get(User, created.user_id) is None
        assert await persisted.count(UserRole, UserRole.UserId == created.user_id) == 0
        assert await persisted.count(UserClaim, UserClaim.UserId == created.user_id) == 0
        save_spy.assert_awaited_once()

    async def test_failed_delete_keeps_every_row(self, staff_service, unit_of_work, persisted, failing_trigger):
        created = await staff_service.create_staff(unit_of_work, _create_request())
        await failing_trigger("BEFORE DELETE ON Users")
        before = await _staff_and_user_counts(persisted)

        with pytest.raises(PersistenceError):
            await staff_service.delete_staff(unit_of_work, created.user_id)

        assert await _staff_and_user_counts(persisted) == before
        assert await _roles_of(persisted, created.user_id) == [AppConstants.StaffRoleId]

    async def test_staff_member_with_accounts_is_restricted(self, staff_service, unit_of_work, persisted, bank):
        before = await _staff_and_user_counts(persisted)

        with pytest.raises(DeleteRestrictedError, match="has accounts"):
            await staff_service.delete_staff(unit_of_work, bank.user_ids["Dee"])

        assert await _staff_and_user_counts(persisted) == before

    async def test_staff_member_cannot_also_be_a_customer(self, staff_service, unit_of_work, persisted):
        # A user belongs to one user type: the database refuses a customer record for a staff-type user, so a staff
        # member is never also a customer.
        created = await staff_service.create_staff(unit_of_work, _create_request())

        with pytest.raises(IntegrityError):
            await unit_of_work.customers.add_single_async(Customer(UserId=created.user_id, Address="2 Side Street"))

        assert await persisted.count(Customer, Customer.UserId == created.user_id) == 0
        await staff_service.delete_staff(unit_of_work, created.user_id)
        assert await persisted.get(Staff, created.staff_id) is None

    @pytest.mark.parametrize("user", ["customer", "missing"])
    async def test_user_who_is_not_staff_is_not_found(self, staff_service, unit_of_work, bank, user):
        user_id = bank.user_ids["Ada"] if user == "customer" else MISSING_USER_ID

        with pytest.raises(NotFoundError):
            await staff_service.delete_staff(unit_of_work, user_id)
