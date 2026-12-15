"""RoleAndClaimService (Services/Implementations/role_and_claim_service.py), run through a unit of work on the SQLite
test database.

The `bank` rows (tests/unit/Data/conftest.py): the seeded roles Customer (1, customer user type), Staff (2), Admin (3)
and SuperAdmin (4) (staff user type); customers Ada, Ben and Cy with the customer role and staff member Dee with the
staff role. No claims.
"""
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio
from pydantic import ValidationError
from sqlalchemy import select

from Data.Implementations.unit_of_work import UnitOfWork
from Models.Constants.app_constants import AppConstants
from Models.Dtos.Request.claim_request import ClaimRequest
from Models.Dtos.Request.pagination_request import PaginationRequest
from Models.Dtos.Request.role_claim_request import RoleClaimRequest
from Models.Dtos.Request.role_claims_request import RoleClaimsRequest
from Models.Dtos.Request.role_create_request import RoleCreateRequest
from Models.Dtos.Request.role_filter_request import RoleFilterRequest
from Models.Dtos.Request.role_update_request import RoleUpdateRequest
from Models.Dtos.Request.roles_create_request import RolesCreateRequest
from Models.Dtos.Request.role_users_move_request import RoleUsersMoveRequest
from Models.Dtos.Request.roles_update_request import RolesUpdateRequest
from Models.Dtos.Request.user_claim_request import UserClaimRequest
from Models.Dtos.Request.user_claims_request import UserClaimsRequest
from Models.Dtos.Request.user_role_change_request import UserRoleChangeRequest
from Models.Dtos.Request.user_role_request import UserRoleRequest
from Models.Dtos.Response.claim_response import ClaimResponse
from Models.Dtos.Response.paged_response import PagedResponse
from Models.Dtos.Response.role_claim_response import RoleClaimResponse
from Models.Dtos.Response.role_response import RoleResponse
from Models.Dtos.Response.user_claim_response import UserClaimResponse
from Models.Dtos.Response.user_role_response import UserRoleResponse
from Models.Entities import Role, RoleClaim, Staff, User, UserClaim, UserRole
from Services.Exceptions.domain_exceptions import (BusinessRuleError, ConflictError, DeleteRestrictedError,
                                                   InvalidInputError, NotFoundError, PersistenceError, ServiceError)
from Services.Implementations.role_and_claim_service import RoleAndClaimService
from Services.Interfaces.i_role_and_claim_service import IRoleAndClaimService
from tests.unit.Services.conftest import SERVICE_TEST_MARKS
from tests.unit.Services.service_contract import assert_implements, assert_takes_the_unit_of_work_first, operations

pytestmark = SERVICE_TEST_MARKS

MISSING_USER_ID = uuid.UUID(int=404)
MISSING_CLAIM_ID = uuid.UUID(int=405)
MISSING_ROLE_ID = 99
SEEDED_ROLE_IDS = [AppConstants.CustomerRoleId, AppConstants.StaffRoleId, AppConstants.AdminRoleId,
                   AppConstants.SuperAdminRoleId]
SEEDED_ROLE_NAMES = ["customer", "staff", "admin", "super-admin"]


def _create(code="AUDITOR", name="Auditor", user_type_id=AppConstants.StaffUserTypeId):
    return RoleCreateRequest(code=code, name=name, user_type_id=user_type_id)


def _claim(value="GET /api/accounts", claim_type="endpoint"):
    return ClaimRequest(claim_type=claim_type, claim_value=value)


async def _role_of(persisted, user_id):
    return [user_role.RoleId for user_role in await persisted.all(select(UserRole).where(UserRole.UserId == user_id))]


async def _claims_of_user(persisted, user_id):
    claims = await persisted.all(select(UserClaim).where(UserClaim.UserId == user_id))
    return sorted((claim.ClaimType, claim.ClaimValue, claim.Active) for claim in claims)


async def _claims_of_role(persisted, role_id):
    claims = await persisted.all(select(RoleClaim).where(RoleClaim.RoleId == role_id))
    return sorted((claim.ClaimType, claim.ClaimValue, claim.Active) for claim in claims)


@pytest.fixture
def service(role_and_claim_service):
    return role_and_claim_service


@pytest.fixture
def add_role(session_factory):
    """Commit a role (outside the unit of work under test); returns its Id."""

    async def _add_role(code="AUDITOR", name="Auditor", user_type_id=AppConstants.StaffUserTypeId, active=True):
        async with session_factory() as session:
            role = Role(Code=code, Name=name, UserTypeId=user_type_id, Active=active)
            session.add(role)
            await session.commit()
            return role.Id

    return _add_role


@pytest.fixture
def add_claim(session_factory):
    """Commit a claim of a user (``user_id``) or of a role (``role_id``); returns its Id."""

    async def _add_claim(value="GET /api/accounts", *, user_id=None, role_id=None, active=True):
        async with session_factory() as session:
            claim = (UserClaim(UserId=user_id, ClaimType="endpoint", ClaimValue=value, Active=active)
                     if user_id is not None else
                     RoleClaim(RoleId=role_id, ClaimType="endpoint", ClaimValue=value, Active=active))
            session.add(claim)
            await session.commit()
            return claim.Id

    return _add_claim


@pytest_asyncio.fixture
async def roleless_user(session_factory, bank):
    """A staff-type user without a role (committed) - a user from before every user was given one."""
    async with session_factory() as session:
        user = User(LastName="Quinn", FirstName="Eve", Email="example20@example.com", Password="hash",
                    UserTypeId=bank.user_type_ids["Staff"])
        session.add(user)
        await session.commit()
        return user.Id


# ---------------------------------------------------------------------------
# Contract and dependency injection
# ---------------------------------------------------------------------------

def test_implements_its_interface():
    assert_implements(RoleAndClaimService, IRoleAndClaimService)


@pytest.mark.parametrize("name", operations(IRoleAndClaimService))
def test_every_operation_takes_the_callers_unit_of_work(name):
    assert_takes_the_unit_of_work_first(RoleAndClaimService, IRoleAndClaimService, name)


def test_a_role_is_never_taken_from_a_user_without_a_new_one():
    # There is no operation that leaves a user without a role: change_user_role() replaces it.
    assert "remove_user_from_role" not in operations(IRoleAndClaimService)
    assert "change_user_role" in operations(IRoleAndClaimService)


@pytest.mark.asyncio
class TestInteractions:
    """The service works on the caller's unit of work and saves once (mocks)."""

    async def test_create_role_stages_the_role_and_saves_once(self, mock_unit_of_work):
        mock_unit_of_work.user_types.get_range_async.return_value = [MagicMock(Id=2, Active=True)]
        mock_unit_of_work.roles.get_range_async.return_value = []
        mock_unit_of_work.roles.add_range.side_effect = lambda roles: roles

        async def save_assigning_keys():
            role = mock_unit_of_work.roles.add_range.call_args.args[0][0]
            role.Id, role.Active = 5, True

        mock_unit_of_work.save_changes_async.side_effect = save_assigning_keys

        response = await RoleAndClaimService().create_role(mock_unit_of_work, _create())

        [role] = mock_unit_of_work.roles.add_range.call_args.args[0]
        assert (role.Code, role.Name, role.UserTypeId) == ("AUDITOR", "Auditor", AppConstants.StaffUserTypeId)
        mock_unit_of_work.save_changes_async.assert_awaited_once()
        assert (response.role_id, response.code, response.active) == (5, "AUDITOR", True)

    async def test_nothing_is_staged_when_a_check_fails(self, mock_unit_of_work):
        mock_unit_of_work.user_types.get_range_async.return_value = []  # the user type does not exist

        with pytest.raises(NotFoundError):
            await RoleAndClaimService().create_role(mock_unit_of_work, _create())

        mock_unit_of_work.roles.add_range.assert_not_called()
        mock_unit_of_work.save_changes_async.assert_not_awaited()


# ---------------------------------------------------------------------------
# create_role / create_roles
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestCreateRole:
    async def test_creates_an_active_role_of_a_user_type(self, service, unit_of_work, persisted, save_spy):
        response = await service.create_role(unit_of_work, _create(code="internal_auditor", name="Internal Auditor"))

        stored = await persisted.get(Role, response.role_id)
        assert isinstance(response, RoleResponse)
        assert (response.code, response.name, response.user_type_id, response.active) == \
            ("INTERNAL_AUDITOR", "Internal Auditor", AppConstants.StaffUserTypeId, True)
        assert (stored.Code, stored.Name, stored.UserTypeId, stored.Active) == \
            ("INTERNAL_AUDITOR", "Internal Auditor", AppConstants.StaffUserTypeId, True)
        save_spy.assert_awaited_once()

    async def test_role_of_the_customer_user_type(self, service, unit_of_work, persisted):
        response = await service.create_role(unit_of_work, _create(code="PREMIUM", name="Premium Customer",
                                                                   user_type_id=AppConstants.CustomerUserTypeId))

        assert (await persisted.get(Role, response.role_id)).UserTypeId == AppConstants.CustomerUserTypeId

    @pytest.mark.parametrize("code, name, message", [
        ("ADMIN", "Auditor", "role codes are already in use: 'ADMIN'"),
        ("AUDITOR", "admin", "role names are already in use: 'Admin'"),        # names compared without case
        ("AUDITOR", "SuperAdmin", "role names are already in use: 'SuperAdmin'"),
    ], ids=["code", "name-other-case", "name"])
    async def test_code_or_name_in_use_is_a_conflict(self, service, unit_of_work, persisted, save_spy, code, name,
                                                     message):
        with pytest.raises(ConflictError, match=message):
            await service.create_role(unit_of_work, _create(code=code, name=name))

        assert await persisted.count(Role) == 4
        save_spy.assert_not_awaited()

    @pytest.mark.parametrize("code, name, message", [
        ("ADMIN", "Auditor", "A role with this code already exists."),
        ("AUDITOR", "Admin", "A role with this name already exists."),
    ], ids=["code", "name"])
    async def test_code_or_name_taken_between_the_check_and_the_save_is_a_conflict(
            self, service, unit_of_work, persisted, monkeypatch, code, name, message):
        # The checks pass, but the unique keys of the database refuse the save.
        monkeypatch.setattr(unit_of_work.roles, "get_range_async", AsyncMock(return_value=[]))

        with pytest.raises(ConflictError) as exc_info:
            await service.create_role(unit_of_work, _create(code=code, name=name))

        assert exc_info.value.message == message
        assert type(exc_info.value.__cause__).__name__ == "IntegrityError"
        assert await persisted.count(Role) == 4

    async def test_unknown_user_type_is_not_found(self, service, unit_of_work, persisted, save_spy):
        with pytest.raises(NotFoundError, match="User type with Id 9 does not exist"):
            await service.create_role(unit_of_work, _create(user_type_id=9))

        assert await persisted.count(Role) == 4
        save_spy.assert_not_awaited()

    async def test_inactive_user_type_is_refused(self, service, unit_of_work, persisted, set_user_type_active):
        await set_user_type_active(AppConstants.StaffUserTypeId, False)

        with pytest.raises(BusinessRuleError, match="is not active; no role can be created for it"):
            await service.create_role(unit_of_work, _create())

        assert await persisted.count(Role) == 4


@pytest.mark.asyncio
class TestCreateRoles:
    async def test_creates_every_role_in_one_save_in_the_order_of_the_request(self, service, unit_of_work, persisted,
                                                                             save_spy):
        responses = await service.create_roles(unit_of_work, RolesCreateRequest(roles=[
            _create("AUDITOR", "Auditor"), _create("PREMIUM", "Premium", AppConstants.CustomerUserTypeId)]))

        assert [(response.code, response.user_type_id, response.active) for response in responses] == \
            [("AUDITOR", AppConstants.StaffUserTypeId, True), ("PREMIUM", AppConstants.CustomerUserTypeId, True)]
        assert [(await persisted.get(Role, response.role_id)).Code for response in responses] == ["AUDITOR", "PREMIUM"]
        save_spy.assert_awaited_once()

    @pytest.mark.parametrize("second, error, message", [
        (_create("ADMIN", "Other"), ConflictError, "codes are already in use: 'ADMIN'"),
        (_create("OTHER", "Staff"), ConflictError, "names are already in use: 'Staff'"),
        (_create("OTHER", "Other", 9), NotFoundError, "User type with Id 9"),
    ], ids=["code-in-use", "name-in-use", "unknown-user-type"])
    async def test_one_refused_role_creates_none(self, service, unit_of_work, persisted, save_spy, second, error,
                                                 message):
        with pytest.raises(error, match=message):
            await service.create_roles(unit_of_work, RolesCreateRequest(roles=[_create(), second]))

        assert await persisted.count(Role) == 4
        save_spy.assert_not_awaited()

    async def test_failed_save_creates_none(self, service, unit_of_work, persisted, failing_trigger):
        await failing_trigger("BEFORE INSERT ON Roles WHEN NEW.Code = 'SECOND'")

        with pytest.raises(PersistenceError):
            await service.create_roles(unit_of_work, RolesCreateRequest(roles=[
                _create("FIRST", "First"), _create("SECOND", "Second")]))

        assert await persisted.count(Role) == 4


# ---------------------------------------------------------------------------
# get_role_by_id / get_roles
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestGetRoles:
    async def test_get_role_by_id(self, service, unit_of_work, save_spy):
        response = await service.get_role_by_id(unit_of_work, AppConstants.SuperAdminRoleId)

        assert response == RoleResponse(role_id=4, code="SUPER_ADMIN", name="SuperAdmin",
                                        user_type_id=AppConstants.StaffUserTypeId, active=True)
        save_spy.assert_not_awaited()

    async def test_missing_role_is_not_found(self, service, unit_of_work):
        with pytest.raises(NotFoundError, match=f"Role with Id {MISSING_ROLE_ID}"):
            await service.get_role_by_id(unit_of_work, MISSING_ROLE_ID)

    async def test_without_a_filter_one_page_of_every_role_ordered_by_id(self, service, unit_of_work):
        page = await service.get_roles(unit_of_work, RoleFilterRequest())

        assert isinstance(page, PagedResponse)
        assert (page.total_count, page.page, page.page_size) == (4, 1, 10)
        assert [role.code for role in page.items] == ["CUSTOMER", "STAFF", "ADMIN", "SUPER_ADMIN"]

    @pytest.mark.parametrize("request_values, expected", [
        ({"active": True}, ["CUSTOMER", "STAFF", "ADMIN", "SUPER_ADMIN", "PREMIUM"]),
        ({"active": False}, ["AUDITOR"]),
        ({"user_type_id": AppConstants.CustomerUserTypeId}, ["CUSTOMER", "PREMIUM"]),
        ({"user_type_id": AppConstants.StaffUserTypeId, "active": True}, ["STAFF", "ADMIN", "SUPER_ADMIN"]),
        ({"search_term": "admin"}, ["ADMIN", "SUPER_ADMIN"]),              # code or name, without regard to case
        ({"search_term": "Premium"}, ["PREMIUM"]),
        ({"search_term": "%"}, []),                                        # % is matched literally
    ], ids=["active", "inactive", "user-type", "user-type-and-active", "search", "search-name", "search-percent"])
    async def test_filters(self, service, unit_of_work, add_role, request_values, expected):
        await add_role("AUDITOR", "Auditor", active=False)
        await add_role("PREMIUM", "Premium Customer", AppConstants.CustomerUserTypeId)

        page = await service.get_roles(unit_of_work, RoleFilterRequest(**request_values))

        assert [role.code for role in page.items] == expected
        assert page.total_count == len(expected)

    async def test_pages(self, service, unit_of_work):
        page = await service.get_roles(unit_of_work, RoleFilterRequest(page=2, page_size=3))

        assert (page.total_count, [role.role_id for role in page.items]) == (4, [AppConstants.SuperAdminRoleId])


# ---------------------------------------------------------------------------
# update_role / update_roles
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestUpdateRole:
    async def test_renames_the_role_and_keeps_its_code_and_user_type(self, service, unit_of_work, persisted, add_role,
                                                                     save_spy):
        role_id = await add_role()

        response = await service.update_role(unit_of_work, role_id, RoleUpdateRequest(name="Internal Auditor"))

        stored = await persisted.get(Role, role_id)
        assert (response.name, response.code, response.user_type_id) == \
            ("Internal Auditor", "AUDITOR", AppConstants.StaffUserTypeId)
        assert (stored.Name, stored.Code, stored.UserTypeId) == ("Internal Auditor", "AUDITOR",
                                                                 AppConstants.StaffUserTypeId)
        save_spy.assert_awaited_once()

    async def test_seeded_role_can_be_renamed(self, service, unit_of_work, persisted):
        response = await service.update_role(unit_of_work, AppConstants.AdminRoleId,
                                             RoleUpdateRequest(name="Administrator"))

        assert (response.code, response.name) == ("ADMIN", "Administrator")
        assert (await persisted.get(Role, AppConstants.AdminRoleId)).Code == "ADMIN"

    async def test_keeping_the_own_name_is_allowed(self, service, unit_of_work):
        response = await service.update_role(unit_of_work, AppConstants.AdminRoleId, RoleUpdateRequest(name="Admin"))

        assert response.name == "Admin"

    async def test_changing_only_the_case_of_the_own_name_is_allowed(self, service, unit_of_work):
        response = await service.update_role(unit_of_work, AppConstants.AdminRoleId, RoleUpdateRequest(name="ADMIN"))

        assert response.name == "ADMIN"

    @pytest.mark.parametrize("name", ["Staff", "superadmin"])
    async def test_name_of_another_role_is_a_conflict(self, service, unit_of_work, persisted, save_spy, name):
        with pytest.raises(ConflictError, match="role names are already in use"):
            await service.update_role(unit_of_work, AppConstants.AdminRoleId, RoleUpdateRequest(name=name))

        assert (await persisted.get(Role, AppConstants.AdminRoleId)).Name == "Admin"
        save_spy.assert_not_awaited()

    async def test_missing_role_is_not_found(self, service, unit_of_work, save_spy):
        with pytest.raises(NotFoundError):
            await service.update_role(unit_of_work, MISSING_ROLE_ID, RoleUpdateRequest(name="Other"))

        save_spy.assert_not_awaited()


@pytest.mark.asyncio
class TestUpdateRoles:
    async def test_renames_every_role_in_one_save(self, service, unit_of_work, persisted, save_spy):
        responses = await service.update_roles(unit_of_work, RolesUpdateRequest(roles=[
            {"role_id": AppConstants.AdminRoleId, "name": "Administrator"},
            {"role_id": AppConstants.StaffRoleId, "name": "Teller"}]))

        assert [(response.role_id, response.name) for response in responses] == \
            [(AppConstants.AdminRoleId, "Administrator"), (AppConstants.StaffRoleId, "Teller")]
        assert [(await persisted.get(Role, role_id)).Name for role_id in (3, 2)] == ["Administrator", "Teller"]
        save_spy.assert_awaited_once()

    async def test_names_cannot_be_swapped_in_one_call(self, service, unit_of_work, persisted, save_spy):
        with pytest.raises(ConflictError):
            await service.update_roles(unit_of_work, RolesUpdateRequest(roles=[
                {"role_id": AppConstants.AdminRoleId, "name": "Staff"},
                {"role_id": AppConstants.StaffRoleId, "name": "Admin"}]))

        assert [(await persisted.get(Role, role_id)).Name for role_id in (3, 2)] == ["Admin", "Staff"]
        save_spy.assert_not_awaited()

    @pytest.mark.parametrize("second, error", [
        ({"role_id": MISSING_ROLE_ID, "name": "Other"}, NotFoundError),
        ({"role_id": AppConstants.StaffRoleId, "name": "Customer"}, ConflictError),
    ], ids=["missing-role", "name-in-use"])
    async def test_one_refused_rename_renames_none(self, service, unit_of_work, persisted, save_spy, second, error):
        with pytest.raises(error):
            await service.update_roles(unit_of_work, RolesUpdateRequest(roles=[
                {"role_id": AppConstants.AdminRoleId, "name": "Administrator"}, second]))

        assert (await persisted.get(Role, AppConstants.AdminRoleId)).Name == "Admin"
        save_spy.assert_not_awaited()

    async def test_failed_save_renames_none(self, service, unit_of_work, persisted, failing_trigger):
        await failing_trigger("BEFORE UPDATE ON Roles WHEN NEW.Name = 'Teller'")

        with pytest.raises(PersistenceError):
            await service.update_roles(unit_of_work, RolesUpdateRequest(roles=[
                {"role_id": AppConstants.AdminRoleId, "name": "Administrator"},
                {"role_id": AppConstants.StaffRoleId, "name": "Teller"}]))

        assert [(await persisted.get(Role, role_id)).Name for role_id in (3, 2)] == ["Admin", "Staff"]


# ---------------------------------------------------------------------------
# toggle_role_active_status
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestToggleRoleActiveStatus:
    async def test_deactivates_and_activates_a_role(self, service, unit_of_work, persisted, add_role, save_spy):
        role_id = await add_role()

        assert await service.toggle_role_active_status(unit_of_work, role_id) is False
        assert (await persisted.get(Role, role_id)).Active is False
        assert await service.toggle_role_active_status(unit_of_work, role_id) is True
        assert (await persisted.get(Role, role_id)).Active is True
        assert save_spy.await_count == 2

    @pytest.mark.parametrize("role_id", SEEDED_ROLE_IDS, ids=SEEDED_ROLE_NAMES)
    async def test_seeded_role_cannot_be_deactivated(self, service, unit_of_work, persisted, save_spy, role_id):
        with pytest.raises(BusinessRuleError, match="one of the application's own roles and cannot be deactivated"):
            await service.toggle_role_active_status(unit_of_work, role_id)

        assert (await persisted.get(Role, role_id)).Active is True
        save_spy.assert_not_awaited()

    async def test_seeded_role_that_is_inactive_can_be_activated(self, service, unit_of_work, persisted,
                                                                 set_role_active):
        await set_role_active(AppConstants.AdminRoleId, False)

        assert await service.toggle_role_active_status(unit_of_work, AppConstants.AdminRoleId) is True
        assert (await persisted.get(Role, AppConstants.AdminRoleId)).Active is True

    async def test_role_that_users_have_cannot_be_deactivated(self, service, unit_of_work, persisted, add_role, bank,
                                                              save_spy):
        # A user's role is always active: only a role nobody has can be deactivated.
        role_id = await add_role()
        await service.change_user_role(unit_of_work, UserRoleChangeRequest(
            user_id=bank.user_ids["Dee"], role_id=AppConstants.StaffRoleId, new_role_id=role_id))
        save_spy.reset_mock()

        with pytest.raises(BusinessRuleError, match="'Auditor' is given to 1 user\\(s\\) and cannot be deactivated"):
            await service.toggle_role_active_status(unit_of_work, role_id)

        assert (await persisted.get(Role, role_id)).Active is True
        assert await _role_of(persisted, bank.user_ids["Dee"]) == [role_id]
        save_spy.assert_not_awaited()

    async def test_role_can_be_deactivated_once_its_users_have_moved(self, service, unit_of_work, persisted, add_role,
                                                                    bank):
        role_id = await add_role()
        await service.change_user_role(unit_of_work, UserRoleChangeRequest(
            user_id=bank.user_ids["Dee"], role_id=AppConstants.StaffRoleId, new_role_id=role_id))

        await service.move_users_to_role(unit_of_work, RoleUsersMoveRequest(role_id=role_id,
                                                                            new_role_id=AppConstants.AdminRoleId))

        assert await service.toggle_role_active_status(unit_of_work, role_id) is False
        assert await _role_of(persisted, bank.user_ids["Dee"]) == [AppConstants.AdminRoleId]

    async def test_inactive_role_can_be_activated_whatever_its_users(self, service, unit_of_work, persisted, bank,
                                                                   set_role_active):
        # (Only possible for data from before the rule: the Staff role, which Dee has, deactivated directly.)
        await set_role_active(AppConstants.StaffRoleId, False)

        assert await service.toggle_role_active_status(unit_of_work, AppConstants.StaffRoleId) is True

    async def test_role_is_locked_while_its_status_changes(self, service, unit_of_work, add_role, monkeypatch):
        role_id = await add_role()
        spy = AsyncMock(wraps=unit_of_work.roles.get_by_id_async)
        monkeypatch.setattr(unit_of_work.roles, "get_by_id_async", spy)

        await service.toggle_role_active_status(unit_of_work, role_id)

        assert spy.await_args.kwargs["for_update"] is True

    async def test_missing_role_is_not_found(self, service, unit_of_work):
        with pytest.raises(NotFoundError):
            await service.toggle_role_active_status(unit_of_work, MISSING_ROLE_ID)


# ---------------------------------------------------------------------------
# delete_role / delete_roles
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestDeleteRole:
    async def test_deletes_an_unused_role_with_its_claims(self, service, unit_of_work, persisted, add_role, add_claim,
                                                          save_spy):
        role_id = await add_role()
        await add_claim("GET /api/audits", role_id=role_id)

        await service.delete_role(unit_of_work, role_id)

        assert await persisted.get(Role, role_id) is None
        assert await persisted.count(RoleClaim, RoleClaim.RoleId == role_id) == 0
        save_spy.assert_awaited_once()

    @pytest.mark.parametrize("role_id", SEEDED_ROLE_IDS, ids=SEEDED_ROLE_NAMES)
    async def test_seeded_role_cannot_be_deleted(self, service, unit_of_work, persisted, save_spy, role_id):
        with pytest.raises(BusinessRuleError, match="the application's own roles cannot be deleted"):
            await service.delete_role(unit_of_work, role_id)

        assert await persisted.get(Role, role_id) is not None
        save_spy.assert_not_awaited()

    async def test_seeded_role_is_recognised_by_its_code_after_a_rename(self, service, unit_of_work, persisted):
        await service.update_role(unit_of_work, AppConstants.SuperAdminRoleId, RoleUpdateRequest(name="Root"))

        with pytest.raises(BusinessRuleError, match="Role 'Root': the application's own roles cannot be deleted"):
            await service.delete_role(unit_of_work, AppConstants.SuperAdminRoleId)

        assert await persisted.get(Role, AppConstants.SuperAdminRoleId) is not None

    async def test_role_given_to_users_cannot_be_deleted(self, service, unit_of_work, persisted, add_role, add_claim,
                                                         bank, save_spy):
        role_id = await add_role()
        await add_claim("GET /api/audits", role_id=role_id)
        await service.change_user_role(unit_of_work, UserRoleChangeRequest(
            user_id=bank.user_ids["Dee"], role_id=AppConstants.StaffRoleId, new_role_id=role_id))
        save_spy.reset_mock()

        with pytest.raises(DeleteRestrictedError, match="Role 'Auditor': still given to users"):
            await service.delete_role(unit_of_work, role_id)

        assert await persisted.get(Role, role_id) is not None
        assert await persisted.count(RoleClaim, RoleClaim.RoleId == role_id) == 1  # its claims are kept too
        save_spy.assert_not_awaited()

    async def test_failed_delete_keeps_the_role_and_its_claims(self, service, unit_of_work, persisted, add_role,
                                                               add_claim, failing_trigger):
        role_id = await add_role()
        await add_claim("GET /api/audits", role_id=role_id)
        await failing_trigger("BEFORE DELETE ON Roles")

        with pytest.raises(PersistenceError):
            await service.delete_role(unit_of_work, role_id)

        assert await persisted.get(Role, role_id) is not None
        assert await persisted.count(RoleClaim, RoleClaim.RoleId == role_id) == 1

    async def test_missing_role_is_not_found(self, service, unit_of_work):
        with pytest.raises(NotFoundError, match=f"Roles with Id {MISSING_ROLE_ID} do not exist"):
            await service.delete_role(unit_of_work, MISSING_ROLE_ID)


@pytest.mark.asyncio
class TestDeleteRoles:
    async def test_deletes_every_role_and_their_claims_in_one_save(self, service, unit_of_work, persisted, add_role,
                                                                   add_claim, save_spy):
        role_ids = [await add_role("AUDITOR", "Auditor"), await add_role("TRAINEE", "Trainee")]
        await add_claim("GET /api/audits", role_id=role_ids[0])

        await service.delete_roles(unit_of_work, role_ids)

        assert [await persisted.get(Role, role_id) for role_id in role_ids] == [None, None]
        assert await persisted.count(RoleClaim) == 0
        save_spy.assert_awaited_once()

    @pytest.mark.parametrize("other, error", [
        (MISSING_ROLE_ID, NotFoundError),
        (AppConstants.AdminRoleId, BusinessRuleError),
        (AppConstants.StaffRoleId, BusinessRuleError),   # seeded, and in use
    ], ids=["missing", "seeded", "seeded-in-use"])
    async def test_one_refused_role_deletes_none(self, service, unit_of_work, persisted, add_role, save_spy, other,
                                                 error):
        role_id = await add_role()

        with pytest.raises(error):
            await service.delete_roles(unit_of_work, [role_id, other])

        assert await persisted.get(Role, role_id) is not None
        save_spy.assert_not_awaited()

    async def test_role_in_use_deletes_none(self, service, unit_of_work, persisted, add_role, bank):
        unused, used = await add_role("TRAINEE", "Trainee"), await add_role()
        await service.change_user_role(unit_of_work, UserRoleChangeRequest(
            user_id=bank.user_ids["Dee"], role_id=AppConstants.StaffRoleId, new_role_id=used))

        with pytest.raises(DeleteRestrictedError, match="Role 'Auditor': still given to users"):
            await service.delete_roles(unit_of_work, [unused, used])

        assert await persisted.get(Role, unused) is not None

    @pytest.mark.parametrize("role_ids", [[], [5, 5], list(range(1, 102)), [0]],
                             ids=["none", "twice", "too-many", "zero"])
    async def test_invalid_identifiers_are_refused(self, service, unit_of_work, save_spy, role_ids):
        with pytest.raises(InvalidInputError, match="Invalid role ids"):
            await service.delete_roles(unit_of_work, role_ids)

        save_spy.assert_not_awaited()


# ---------------------------------------------------------------------------
# The role of a user: get_user_role / get_users_in_role
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestGetUserRole:
    async def test_the_role_of_a_user(self, service, unit_of_work, bank, save_spy):
        response = await service.get_user_role(unit_of_work, bank.user_ids["Dee"])

        assert isinstance(response, UserRoleResponse)
        assert (response.user_role_id, response.user_id, response.role_id, response.role_name, response.active) == \
            (bank.user_role_ids["Dee"], bank.user_ids["Dee"], AppConstants.StaffRoleId, "Staff", True)
        save_spy.assert_not_awaited()

    async def test_user_without_a_role_is_not_found(self, service, unit_of_work, roleless_user):
        with pytest.raises(NotFoundError, match="has no role"):
            await service.get_user_role(unit_of_work, roleless_user)

    async def test_missing_user_is_not_found(self, service, unit_of_work):
        with pytest.raises(NotFoundError, match="User with Id"):
            await service.get_user_role(unit_of_work, MISSING_USER_ID)

    async def test_users_in_a_role(self, service, unit_of_work, bank):
        page = await service.get_users_in_role(unit_of_work, AppConstants.CustomerRoleId, PaginationRequest())

        assert page.total_count == 3
        assert {item.user_id for item in page.items} == {bank.user_ids[name] for name in ("Ada", "Ben", "Cy")}
        assert {item.role_name for item in page.items} == {"Customer"}

    async def test_users_in_a_role_are_paged_and_searched(self, service, unit_of_work, bank):
        searched = await service.get_users_in_role(unit_of_work, AppConstants.CustomerRoleId,
                                                   PaginationRequest(search_term="okafor"))
        paged = await service.get_users_in_role(unit_of_work, AppConstants.CustomerRoleId,
                                                PaginationRequest(page=2, page_size=2))

        assert [item.user_id for item in searched.items] == [bank.user_ids["Ben"]]
        assert (paged.total_count, len(paged.items)) == (3, 1)

    async def test_role_without_users_has_an_empty_page(self, service, unit_of_work):
        page = await service.get_users_in_role(unit_of_work, AppConstants.AdminRoleId, PaginationRequest())

        assert (page.total_count, page.items) == (0, [])

    async def test_users_of_a_missing_role_is_not_found(self, service, unit_of_work):
        with pytest.raises(NotFoundError):
            await service.get_users_in_role(unit_of_work, MISSING_ROLE_ID, PaginationRequest())


# ---------------------------------------------------------------------------
# The role of a user: add_user_to_role / change_user_role
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestAddUserToRole:
    async def test_user_without_a_role_gets_an_active_role_of_its_user_type(self, service, unit_of_work, persisted,
                                                                            roleless_user, save_spy):
        response = await service.add_user_to_role(unit_of_work, UserRoleRequest(user_id=roleless_user,
                                                                                role_id=AppConstants.AdminRoleId))

        stored = (await persisted.all(select(UserRole).where(UserRole.UserId == roleless_user)))[0]
        assert (response.role_id, response.role_name, response.active) == (AppConstants.AdminRoleId, "Admin", True)
        assert (stored.RoleId, stored.UserTypeId) == (AppConstants.AdminRoleId, AppConstants.StaffUserTypeId)
        save_spy.assert_awaited_once()

    async def test_inactive_role_is_refused(self, service, unit_of_work, persisted, roleless_user, add_role,
                                            save_spy):
        role_id = await add_role(active=False)

        with pytest.raises(BusinessRuleError, match="is not active; it cannot be given to users"):
            await service.add_user_to_role(unit_of_work, UserRoleRequest(user_id=roleless_user, role_id=role_id))

        assert await _role_of(persisted, roleless_user) == []
        save_spy.assert_not_awaited()

    async def test_role_of_another_user_type_is_refused(self, service, unit_of_work, persisted, roleless_user):
        with pytest.raises(BusinessRuleError, match="not a role a user of user type"):
            await service.add_user_to_role(unit_of_work, UserRoleRequest(user_id=roleless_user,
                                                                         role_id=AppConstants.CustomerRoleId))

        assert await _role_of(persisted, roleless_user) == []

    @pytest.mark.parametrize("role_id, message", [(AppConstants.StaffRoleId, "already has role 2"),
                                                  (AppConstants.AdminRoleId, "already has a role")],
                             ids=["same-role", "other-role"])
    async def test_user_with_a_role_is_a_conflict(self, service, unit_of_work, persisted, bank, save_spy, role_id,
                                                  message):
        # A user has one role; change_user_role() replaces it.
        with pytest.raises(ConflictError, match=message):
            await service.add_user_to_role(unit_of_work, UserRoleRequest(user_id=bank.user_ids["Dee"],
                                                                         role_id=role_id))

        assert await _role_of(persisted, bank.user_ids["Dee"]) == [AppConstants.StaffRoleId]
        save_spy.assert_not_awaited()

    async def test_role_is_locked_until_the_save(self, service, unit_of_work, roleless_user, monkeypatch):
        # The role cannot be deactivated while it is being given.
        spy = AsyncMock(wraps=unit_of_work.roles.get_by_id_async)
        monkeypatch.setattr(unit_of_work.roles, "get_by_id_async", spy)

        await service.add_user_to_role(unit_of_work, UserRoleRequest(user_id=roleless_user,
                                                                     role_id=AppConstants.AdminRoleId))

        assert spy.await_args_list[0].args == (AppConstants.AdminRoleId,)
        assert spy.await_args_list[0].kwargs["for_update"] is True

    @pytest.mark.parametrize("missing", ["user", "role"])
    async def test_missing_user_or_role_is_not_found(self, service, unit_of_work, roleless_user, missing):
        user_id = MISSING_USER_ID if missing == "user" else roleless_user
        role_id = MISSING_ROLE_ID if missing == "role" else AppConstants.AdminRoleId

        with pytest.raises(NotFoundError):
            await service.add_user_to_role(unit_of_work, UserRoleRequest(user_id=user_id, role_id=role_id))


@pytest.mark.asyncio
class TestChangeUserRole:
    @pytest.mark.parametrize("new_role_id, name", [(AppConstants.AdminRoleId, "Admin"),
                                                   (AppConstants.SuperAdminRoleId, "SuperAdmin")])
    async def test_user_moves_to_the_new_role_in_one_save(self, service, unit_of_work, persisted, bank, save_spy,
                                                          new_role_id, name):
        response = await service.change_user_role(unit_of_work, UserRoleChangeRequest(
            user_id=bank.user_ids["Dee"], role_id=AppConstants.StaffRoleId, new_role_id=new_role_id))

        assert (response.user_id, response.role_id, response.role_name) == (bank.user_ids["Dee"], new_role_id, name)
        assert await _role_of(persisted, bank.user_ids["Dee"]) == [new_role_id]      # still exactly one role
        assert (await persisted.get(UserRole, bank.user_role_ids["Dee"])).RoleId == new_role_id   # the same row
        save_spy.assert_awaited_once()

    async def test_role_added_later_can_be_given(self, service, unit_of_work, persisted, bank, add_role):
        premium = await add_role("PREMIUM", "Premium Customer", AppConstants.CustomerUserTypeId)

        await service.change_user_role(unit_of_work, UserRoleChangeRequest(
            user_id=bank.user_ids["Ada"], role_id=AppConstants.CustomerRoleId, new_role_id=premium))

        assert await _role_of(persisted, bank.user_ids["Ada"]) == [premium]

    async def test_user_cannot_be_left_without_a_role(self):
        # Taking a role away needs the role that replaces it: the request refuses one without it.
        with pytest.raises(ValidationError, match="new_role_id"):
            UserRoleChangeRequest(user_id=uuid.uuid4(), role_id=AppConstants.StaffRoleId)

    async def test_inactive_new_role_is_refused(self, service, unit_of_work, persisted, bank, add_role, save_spy):
        role_id = await add_role(active=False)

        with pytest.raises(BusinessRuleError, match="is not active; it cannot be given to users"):
            await service.change_user_role(unit_of_work, UserRoleChangeRequest(
                user_id=bank.user_ids["Dee"], role_id=AppConstants.StaffRoleId, new_role_id=role_id))

        assert await _role_of(persisted, bank.user_ids["Dee"]) == [AppConstants.StaffRoleId]
        save_spy.assert_not_awaited()

    async def test_user_can_leave_an_inactive_role_for_an_active_one(self, service, unit_of_work, persisted, bank,
                                                                     set_role_active):
        await set_role_active(AppConstants.StaffRoleId, False)

        await service.change_user_role(unit_of_work, UserRoleChangeRequest(
            user_id=bank.user_ids["Dee"], role_id=AppConstants.StaffRoleId, new_role_id=AppConstants.AdminRoleId))

        assert await _role_of(persisted, bank.user_ids["Dee"]) == [AppConstants.AdminRoleId]

    @pytest.mark.parametrize("user, role_id, new_role_id", [
        ("Ada", AppConstants.CustomerRoleId, AppConstants.AdminRoleId),       # a customer cannot become an admin
        ("Dee", AppConstants.StaffRoleId, AppConstants.CustomerRoleId),       # a staff member cannot be a customer
    ], ids=["customer-to-admin", "staff-to-customer"])
    async def test_role_of_another_user_type_is_refused(self, service, unit_of_work, persisted, bank, save_spy, user,
                                                        role_id, new_role_id):
        with pytest.raises(BusinessRuleError, match="not a role a user of user type"):
            await service.change_user_role(unit_of_work, UserRoleChangeRequest(
                user_id=bank.user_ids[user], role_id=role_id, new_role_id=new_role_id))

        assert await _role_of(persisted, bank.user_ids[user]) == [role_id]
        save_spy.assert_not_awaited()

    async def test_the_new_role_and_the_users_role_are_locked_in_this_order(self, service, unit_of_work, bank,
                                                                            monkeypatch):
        # SELECT ... FOR UPDATE, held until the save: a second change of the same user waits for this one. The role
        # is locked before the UserRoles row, as by every role operation, so they cannot deadlock each other.
        locks = []
        for repository, name in ((unit_of_work.roles, "get_by_id_async"), (unit_of_work.user_roles, "get_single_async")):
            original = getattr(repository, name)

            async def locking(*args, _original=original, _table=repository.model.__tablename__, **kwargs):
                locks.append((_table, kwargs.get("for_update", False)))
                return await _original(*args, **kwargs)

            monkeypatch.setattr(repository, name, locking)

        await service.change_user_role(unit_of_work, UserRoleChangeRequest(
            user_id=bank.user_ids["Dee"], role_id=AppConstants.StaffRoleId, new_role_id=AppConstants.AdminRoleId))

        assert locks == [("Roles", True), ("UserRoles", True)]

    async def test_second_change_based_on_the_old_role_is_refused_not_applied(self, service, unit_of_work, persisted,
                                                                              bank, session_factory):
        # Two changes of Dee "from Staff": the first one wins, the second finds Dee no longer has the staff role (with
        # the row lock it waits for the first one on MySQL; here they simply run one after the other).
        async with UnitOfWork(session_factory) as other:
            await service.change_user_role(other, UserRoleChangeRequest(
                user_id=bank.user_ids["Dee"], role_id=AppConstants.StaffRoleId, new_role_id=AppConstants.AdminRoleId))

        with pytest.raises(NotFoundError, match="does not have role 2"):
            await service.change_user_role(unit_of_work, UserRoleChangeRequest(
                user_id=bank.user_ids["Dee"], role_id=AppConstants.StaffRoleId,
                new_role_id=AppConstants.SuperAdminRoleId))

        assert await _role_of(persisted, bank.user_ids["Dee"]) == [AppConstants.AdminRoleId]

    async def test_user_must_have_the_role_it_is_moved_from(self, service, unit_of_work, persisted, bank):
        with pytest.raises(NotFoundError, match="does not have role 3"):
            await service.change_user_role(unit_of_work, UserRoleChangeRequest(
                user_id=bank.user_ids["Dee"], role_id=AppConstants.AdminRoleId, new_role_id=AppConstants.SuperAdminRoleId))

        assert await _role_of(persisted, bank.user_ids["Dee"]) == [AppConstants.StaffRoleId]

    async def test_user_without_a_role_is_given_one_with_add_user_to_role(self, service, unit_of_work,
                                                                          roleless_user):
        with pytest.raises(NotFoundError, match="does not have role"):
            await service.change_user_role(unit_of_work, UserRoleChangeRequest(
                user_id=roleless_user, role_id=AppConstants.StaffRoleId, new_role_id=AppConstants.AdminRoleId))

    @pytest.mark.parametrize("missing", ["user", "new-role"])
    async def test_missing_user_or_new_role_is_not_found(self, service, unit_of_work, persisted, bank, missing):
        user_id = MISSING_USER_ID if missing == "user" else bank.user_ids["Dee"]
        new_role_id = MISSING_ROLE_ID if missing == "new-role" else AppConstants.AdminRoleId

        with pytest.raises(NotFoundError):
            await service.change_user_role(unit_of_work, UserRoleChangeRequest(
                user_id=user_id, role_id=AppConstants.StaffRoleId, new_role_id=new_role_id))

        assert await _role_of(persisted, bank.user_ids["Dee"]) == [AppConstants.StaffRoleId]


# ---------------------------------------------------------------------------
# move_users_to_role
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestMoveUsersToRole:
    async def test_every_user_of_the_role_moves_in_one_save(self, service, unit_of_work, persisted, bank, add_role,
                                                            save_spy):
        premium = await add_role("PREMIUM", "Premium Customer", AppConstants.CustomerUserTypeId)

        moved = await service.move_users_to_role(unit_of_work, RoleUsersMoveRequest(
            role_id=AppConstants.CustomerRoleId, new_role_id=premium))

        assert moved == 3
        for name in ("Ada", "Ben", "Cy"):
            assert await _role_of(persisted, bank.user_ids[name]) == [premium]
            # the same UserRoles rows, with their user type
            stored = await persisted.get(UserRole, bank.user_role_ids[name])
            assert (stored.RoleId, stored.UserTypeId) == (premium, AppConstants.CustomerUserTypeId)
        assert await _role_of(persisted, bank.user_ids["Dee"]) == [AppConstants.StaffRoleId]   # other roles stay
        save_spy.assert_awaited_once()

    async def test_role_without_users_moves_none(self, service, unit_of_work, persisted):
        moved = await service.move_users_to_role(unit_of_work, RoleUsersMoveRequest(
            role_id=AppConstants.AdminRoleId, new_role_id=AppConstants.SuperAdminRoleId))

        assert moved == 0

    async def test_inactive_new_role_is_refused(self, service, unit_of_work, persisted, bank, add_role, save_spy):
        role_id = await add_role("PREMIUM", "Premium Customer", AppConstants.CustomerUserTypeId, active=False)

        with pytest.raises(BusinessRuleError, match="is not active; it cannot be given to users"):
            await service.move_users_to_role(unit_of_work, RoleUsersMoveRequest(
                role_id=AppConstants.CustomerRoleId, new_role_id=role_id))

        assert await _role_of(persisted, bank.user_ids["Ada"]) == [AppConstants.CustomerRoleId]
        save_spy.assert_not_awaited()

    async def test_role_of_another_user_type_is_refused(self, service, unit_of_work, persisted, bank, save_spy):
        with pytest.raises(BusinessRuleError, match="not a role a user of user type 1 can have"):
            await service.move_users_to_role(unit_of_work, RoleUsersMoveRequest(
                role_id=AppConstants.CustomerRoleId, new_role_id=AppConstants.AdminRoleId))

        assert await _role_of(persisted, bank.user_ids["Ada"]) == [AppConstants.CustomerRoleId]
        save_spy.assert_not_awaited()

    @pytest.mark.parametrize("role_id, new_role_id", [(MISSING_ROLE_ID, AppConstants.AdminRoleId),
                                                      (AppConstants.StaffRoleId, MISSING_ROLE_ID)],
                             ids=["role", "new-role"])
    async def test_missing_role_is_not_found(self, service, unit_of_work, persisted, bank, role_id, new_role_id):
        with pytest.raises(NotFoundError, match=f"Roles with Id {MISSING_ROLE_ID} do not exist"):
            await service.move_users_to_role(unit_of_work, RoleUsersMoveRequest(role_id=role_id,
                                                                                new_role_id=new_role_id))

        assert await _role_of(persisted, bank.user_ids["Dee"]) == [AppConstants.StaffRoleId]

    async def test_users_cannot_be_moved_to_their_own_role(self):
        with pytest.raises(ValidationError, match="new_role_id must be another role"):
            RoleUsersMoveRequest(role_id=AppConstants.StaffRoleId, new_role_id=AppConstants.StaffRoleId)

    async def test_failed_save_moves_none(self, service, unit_of_work, persisted, bank, add_role, failing_trigger):
        premium = await add_role("PREMIUM", "Premium Customer", AppConstants.CustomerUserTypeId)
        await failing_trigger(f"BEFORE UPDATE ON UserRoles WHEN NEW.UserId = '{bank.user_ids['Cy'].hex}'")

        with pytest.raises(PersistenceError):
            await service.move_users_to_role(unit_of_work, RoleUsersMoveRequest(
                role_id=AppConstants.CustomerRoleId, new_role_id=premium))

        for name in ("Ada", "Ben", "Cy"):
            assert await _role_of(persisted, bank.user_ids[name]) == [AppConstants.CustomerRoleId]

    async def test_both_roles_are_locked_in_id_order(self, service, unit_of_work, add_role, monkeypatch):
        premium = await add_role("PREMIUM", "Premium Customer", AppConstants.CustomerUserTypeId)
        spy = AsyncMock(wraps=unit_of_work.roles.get_range_async)
        monkeypatch.setattr(unit_of_work.roles, "get_range_async", spy)

        await service.move_users_to_role(unit_of_work, RoleUsersMoveRequest(role_id=premium,
                                                                            new_role_id=AppConstants.CustomerRoleId))

        assert spy.await_args.kwargs["for_update"] is True
        assert [str(term) for term in spy.await_args.kwargs["order_by"]] == [str(Role.Id)]

    async def test_moved_users_keep_their_claims_and_get_the_new_roles(self, service, unit_of_work, bank, add_role,
                                                                       add_claim):
        premium = await add_role("PREMIUM", "Premium Customer", AppConstants.CustomerUserTypeId)
        await add_claim("GET /api/offers", role_id=premium)
        await add_claim("GET /api/accounts", user_id=bank.user_ids["Ada"])

        await service.move_users_to_role(unit_of_work, RoleUsersMoveRequest(
            role_id=AppConstants.CustomerRoleId, new_role_id=premium))

        claims = await service.get_effective_user_claims(unit_of_work, bank.user_ids["Ada"])
        assert [(claim.claim_value, claim.from_role, claim.from_user) for claim in claims] == \
            [("GET /api/accounts", False, True), ("GET /api/offers", True, False)]


# ---------------------------------------------------------------------------
# stage_user_in_role / stage_user_claims: the building blocks of user creation
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestStagingForUserCreation:
    async def test_role_of_a_new_user_goes_through_the_users_navigation(self, service, unit_of_work, persisted, bank,
                                                                       monkeypatch):
        staged = MagicMock(wraps=unit_of_work.user_roles.add_single)
        monkeypatch.setattr(unit_of_work.user_roles, "add_single", staged)
        staff_type = await unit_of_work.user_types.get_by_id_async(bank.user_type_ids["Staff"])
        user = User(LastName="Hopper", FirstName="Grace", Email="example30@example.com", Password="hash",
                    user_type=staff_type, staff=Staff(Position="Manager"))

        user_role = await service.stage_user_in_role(unit_of_work, user, AppConstants.AdminRoleId)

        assert (user.user_role, user_role.role.Id, user_role.UserTypeId) == \
            (user_role, AppConstants.AdminRoleId, AppConstants.StaffUserTypeId)
        staged.assert_not_called()                      # written with the user, not on its own
        unit_of_work.users.add_single(user)             # what the user service does: one add
        await unit_of_work.save_changes_async()
        assert await _role_of(persisted, user.Id) == [AppConstants.AdminRoleId]

    async def test_claims_of_a_new_user_go_through_the_users_navigation(self, service, unit_of_work, persisted, bank,
                                                                       monkeypatch):
        staged = MagicMock(wraps=unit_of_work.user_claims.add_range)
        monkeypatch.setattr(unit_of_work.user_claims, "add_range", staged)
        staff_type = await unit_of_work.user_types.get_by_id_async(bank.user_type_ids["Staff"])
        user = User(LastName="Hopper", FirstName="Grace", Email="example30@example.com", Password="hash",
                    user_type=staff_type, staff=Staff(Position="Manager"))
        await service.stage_user_in_role(unit_of_work, user, AppConstants.StaffRoleId)

        claims = await service.stage_user_claims(unit_of_work, user, [_claim("GET /api/staff"), _claim("Accounts.Read")])

        assert user.claims == claims
        staged.assert_not_called()
        unit_of_work.users.add_single(user)
        await unit_of_work.save_changes_async()
        assert await _claims_of_user(persisted, user.Id) == [("endpoint", "GET /api/staff", True),
                                                             ("endpoint", "accounts.read", True)]

    @pytest.mark.parametrize("loaded", [False, True], ids=["role-not-loaded", "role-loaded"])
    async def test_role_of_a_saved_user_is_staged(self, service, unit_of_work, persisted, roleless_user, loaded):
        user = await unit_of_work.users.get_by_id_async(roleless_user, includes=["user_role"] if loaded else [])

        await service.stage_user_in_role(unit_of_work, user, AppConstants.AdminRoleId)
        await unit_of_work.save_changes_async()

        assert await _role_of(persisted, roleless_user) == [AppConstants.AdminRoleId]

    async def test_claims_of_a_saved_user_are_staged_unless_it_has_them(self, service, unit_of_work, persisted, bank,
                                                                        add_claim):
        await add_claim("GET /api/accounts", user_id=bank.user_ids["Dee"])
        dee = await unit_of_work.users.get_by_id_async(bank.user_ids["Dee"])

        with pytest.raises(ConflictError, match="has these claims already"):
            await service.stage_user_claims(unit_of_work, dee, [_claim("GET /api/staff"), _claim("get /API/accounts")])

        await service.stage_user_claims(unit_of_work, dee, [_claim("GET /api/staff")])
        await unit_of_work.save_changes_async()
        assert [value for _, value, _ in await _claims_of_user(persisted, bank.user_ids["Dee"])] == \
            ["GET /api/accounts", "GET /api/staff"]

    async def test_same_claim_twice_is_refused(self, service, unit_of_work, bank):
        user = User(LastName="Hopper", FirstName="Grace", Email="example30@example.com", Password="hash",
                    UserTypeId=bank.user_type_ids["Staff"])

        with pytest.raises(ConflictError, match="The same claim is given twice"):
            await service.stage_user_claims(unit_of_work, user, [_claim("GET /api/x"), _claim("GET /api/x")])

    async def test_no_claims_stage_nothing(self, service, unit_of_work, bank):
        user = User(LastName="Hopper", FirstName="Grace", Email="example30@example.com", Password="hash",
                    UserTypeId=bank.user_type_ids["Staff"])

        assert await service.stage_user_claims(unit_of_work, user, []) == []
        assert "claims" not in user.__dict__

    @pytest.mark.parametrize("role_id, error, message", [
        (AppConstants.CustomerRoleId, BusinessRuleError, "not a role a user of user type"),
        (MISSING_ROLE_ID, NotFoundError, "Role with Id 99"),
    ], ids=["other-user-type", "missing"])
    async def test_invalid_role_is_refused(self, service, unit_of_work, bank, role_id, error, message):
        user = User(LastName="Hopper", FirstName="Grace", Email="example30@example.com", Password="hash",
                    UserTypeId=bank.user_type_ids["Staff"])

        with pytest.raises(error, match=message):
            await service.stage_user_in_role(unit_of_work, user, role_id)

        assert "user_role" not in user.__dict__

    async def test_inactive_role_is_refused(self, service, unit_of_work, bank, add_role):
        role_id = await add_role(active=False)
        user = User(LastName="Hopper", FirstName="Grace", Email="example30@example.com", Password="hash",
                    UserTypeId=bank.user_type_ids["Staff"])

        with pytest.raises(BusinessRuleError, match="is not active"):
            await service.stage_user_in_role(unit_of_work, user, role_id)

    async def test_user_without_a_user_type_is_refused(self, service, unit_of_work):
        user = User(LastName="Hopper", FirstName="Grace", Email="example30@example.com", Password="hash")

        with pytest.raises(InvalidInputError, match="no user type"):
            await service.stage_user_in_role(unit_of_work, user, AppConstants.StaffRoleId)


# ---------------------------------------------------------------------------
# Claims of users
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestUserClaims:
    async def test_claim_is_given_normalised(self, service, unit_of_work, persisted, bank, save_spy):
        response = await service.add_user_claim(unit_of_work, UserClaimRequest(
            user_id=bank.user_ids["Dee"], claim_type=" Endpoint ", claim_value=" get  /API/Accounts/ "))

        assert isinstance(response, UserClaimResponse)
        assert (response.user_id, response.claim_type, response.claim_value, response.active) == \
            (bank.user_ids["Dee"], "endpoint", "GET /api/accounts", True)
        assert await _claims_of_user(persisted, bank.user_ids["Dee"]) == [("endpoint", "GET /api/accounts", True)]
        save_spy.assert_awaited_once()

    async def test_claim_the_user_has_is_a_conflict_whatever_its_case(self, service, unit_of_work, persisted, bank,
                                                                      add_claim, save_spy):
        await add_claim("GET /api/accounts", user_id=bank.user_ids["Dee"])

        with pytest.raises(ConflictError, match="has these claims already"):
            await service.add_user_claim(unit_of_work, UserClaimRequest(
                user_id=bank.user_ids["Dee"], claim_type="ENDPOINT", claim_value="Get /api/ACCOUNTS"))

        assert len(await _claims_of_user(persisted, bank.user_ids["Dee"])) == 1
        save_spy.assert_not_awaited()

    async def test_claim_taken_between_the_check_and_the_save_is_a_conflict(self, service, unit_of_work, bank,
                                                                            add_claim, monkeypatch):
        await add_claim("GET /api/accounts", user_id=bank.user_ids["Dee"])
        monkeypatch.setattr(unit_of_work.user_claims, "get_range_async", AsyncMock(return_value=[]))

        with pytest.raises(ConflictError) as exc_info:
            await service.add_user_claim(unit_of_work, UserClaimRequest(
                user_id=bank.user_ids["Dee"], claim_type="endpoint", claim_value="GET /api/accounts"))

        assert exc_info.value.message == "The user has this claim already."

    async def test_same_claim_can_be_given_to_several_users(self, service, unit_of_work, persisted, bank):
        for name in ("Ada", "Dee"):
            await service.add_user_claim(unit_of_work, UserClaimRequest(
                user_id=bank.user_ids[name], claim_type="endpoint", claim_value="GET /api/accounts"))

        assert await persisted.count(UserClaim) == 2

    async def test_claim_of_a_missing_user_is_not_found(self, service, unit_of_work, save_spy):
        with pytest.raises(NotFoundError):
            await service.add_user_claim(unit_of_work, UserClaimRequest(
                user_id=MISSING_USER_ID, claim_type="endpoint", claim_value="GET /api/accounts"))

        save_spy.assert_not_awaited()

    async def test_several_claims_are_given_in_one_save(self, service, unit_of_work, persisted, bank, save_spy):
        responses = await service.add_user_claims(unit_of_work, UserClaimsRequest(
            user_id=bank.user_ids["Dee"], claims=[_claim("POST /api/transfers"), _claim("Accounts.Read")]))

        assert [response.claim_value for response in responses] == ["POST /api/transfers", "accounts.read"]
        assert len(await _claims_of_user(persisted, bank.user_ids["Dee"])) == 2
        save_spy.assert_awaited_once()

    async def test_one_claim_the_user_has_gives_none(self, service, unit_of_work, persisted, bank, add_claim):
        await add_claim("GET /api/accounts", user_id=bank.user_ids["Dee"])

        with pytest.raises(ConflictError):
            await service.add_user_claims(unit_of_work, UserClaimsRequest(
                user_id=bank.user_ids["Dee"], claims=[_claim("POST /api/transfers"), _claim("GET /api/accounts")]))

        assert len(await _claims_of_user(persisted, bank.user_ids["Dee"])) == 1

    async def test_claims_are_listed_by_type_and_value(self, service, unit_of_work, bank, add_claim):
        for value in ("POST /api/transfers", "GET /api/accounts"):
            await add_claim(value, user_id=bank.user_ids["Dee"])

        claims = await service.get_user_claims(unit_of_work, bank.user_ids["Dee"])

        assert [claim.claim_value for claim in claims] == ["GET /api/accounts", "POST /api/transfers"]

    async def test_claims_of_a_missing_user_is_not_found(self, service, unit_of_work):
        with pytest.raises(NotFoundError):
            await service.get_user_claims(unit_of_work, MISSING_USER_ID)

    async def test_claim_is_edited(self, service, unit_of_work, persisted, bank, add_claim, save_spy):
        claim_id = await add_claim("GET /api/accounts", user_id=bank.user_ids["Dee"])

        response = await service.update_user_claim(unit_of_work, claim_id, _claim("get /API/Customers"))

        assert (response.claim_id, response.claim_value) == (claim_id, "GET /api/customers")
        assert (await persisted.get(UserClaim, claim_id)).ClaimValue == "GET /api/customers"
        save_spy.assert_awaited_once()

    async def test_editing_a_claim_into_one_the_user_has_is_a_conflict(self, service, unit_of_work, persisted, bank,
                                                                        add_claim):
        claim_id = await add_claim("GET /api/accounts", user_id=bank.user_ids["Dee"])
        await add_claim("GET /api/customers", user_id=bank.user_ids["Dee"])

        with pytest.raises(ConflictError):
            await service.update_user_claim(unit_of_work, claim_id, _claim("GET /api/customers"))

        assert (await persisted.get(UserClaim, claim_id)).ClaimValue == "GET /api/accounts"

    async def test_claim_is_deleted(self, service, unit_of_work, persisted, bank, add_claim, save_spy):
        claim_id = await add_claim(user_id=bank.user_ids["Dee"])

        await service.delete_user_claim(unit_of_work, claim_id)

        assert await persisted.get(UserClaim, claim_id) is None
        save_spy.assert_awaited_once()

    @pytest.mark.parametrize("operation", [
        lambda service, work: service.update_user_claim(work, MISSING_CLAIM_ID, _claim()),
        lambda service, work: service.delete_user_claim(work, MISSING_CLAIM_ID),
        lambda service, work: service.toggle_user_claim_active_status(work, MISSING_CLAIM_ID),
    ], ids=["update", "delete", "toggle"])
    async def test_missing_claim_is_not_found(self, service, unit_of_work, operation):
        with pytest.raises(NotFoundError, match="User claim with Id"):
            await operation(service, unit_of_work)


@pytest.mark.asyncio
class TestUserClaimActiveStatus:
    async def test_claim_is_deactivated_and_activated(self, service, unit_of_work, persisted, bank, add_claim):
        claim_id = await add_claim(user_id=bank.user_ids["Dee"])

        assert await service.toggle_user_claim_active_status(unit_of_work, claim_id) is False
        assert (await persisted.get(UserClaim, claim_id)).Active is False
        assert await service.toggle_user_claim_active_status(unit_of_work, claim_id) is True
        assert (await persisted.get(UserClaim, claim_id)).Active is True

    async def test_several_claims_are_deactivated_in_one_save(self, service, unit_of_work, persisted, bank,
                                                              add_claim, save_spy):
        claim_ids = [await add_claim("GET /api/a", user_id=bank.user_ids["Dee"]),
                     await add_claim("GET /api/b", user_id=bank.user_ids["Ada"]),
                     await add_claim("GET /api/c", user_id=bank.user_ids["Dee"], active=False)]   # stays inactive

        responses = await service.deactivate_user_claims(unit_of_work, claim_ids)

        assert [(response.claim_id, response.active) for response in responses] == \
            [(claim_id, False) for claim_id in claim_ids]
        assert [(await persisted.get(UserClaim, claim_id)).Active for claim_id in claim_ids] == [False] * 3
        save_spy.assert_awaited_once()

    async def test_several_claims_are_activated_again(self, service, unit_of_work, persisted, bank, add_claim):
        claim_ids = [await add_claim("GET /api/a", user_id=bank.user_ids["Dee"], active=False),
                     await add_claim("GET /api/b", user_id=bank.user_ids["Dee"], active=False)]

        await service.activate_user_claims(unit_of_work, claim_ids)

        assert [(await persisted.get(UserClaim, claim_id)).Active for claim_id in claim_ids] == [True, True]

    async def test_missing_claim_deactivates_none(self, service, unit_of_work, persisted, bank, add_claim, save_spy):
        claim_id = await add_claim(user_id=bank.user_ids["Dee"])

        with pytest.raises(NotFoundError, match=f"User claims with Id {MISSING_CLAIM_ID} do not exist"):
            await service.deactivate_user_claims(unit_of_work, [claim_id, MISSING_CLAIM_ID])

        assert (await persisted.get(UserClaim, claim_id)).Active is True
        save_spy.assert_not_awaited()

    async def test_role_claim_is_not_a_user_claim(self, service, unit_of_work, persisted, add_claim):
        claim_id = await add_claim(role_id=AppConstants.AdminRoleId)

        with pytest.raises(NotFoundError):
            await service.deactivate_user_claims(unit_of_work, [claim_id])

        assert (await persisted.get(RoleClaim, claim_id)).Active is True

    @pytest.mark.parametrize("claim_ids", [[], [MISSING_CLAIM_ID, MISSING_CLAIM_ID], ["not-a-guid"]],
                             ids=["none", "twice", "not-a-guid"])
    async def test_invalid_identifiers_are_refused(self, service, unit_of_work, claim_ids):
        with pytest.raises(InvalidInputError, match="Invalid claim ids"):
            await service.deactivate_user_claims(unit_of_work, claim_ids)

    async def test_failed_save_deactivates_none(self, service, unit_of_work, persisted, bank, add_claim,
                                                failing_trigger):
        claim_ids = [await add_claim("GET /api/a", user_id=bank.user_ids["Dee"]),
                     await add_claim("GET /api/b", user_id=bank.user_ids["Dee"])]
        await failing_trigger("BEFORE UPDATE ON UserClaims WHEN NEW.ClaimValue = 'GET /api/b'")

        with pytest.raises(PersistenceError):
            await service.deactivate_user_claims(unit_of_work, claim_ids)

        assert [(await persisted.get(UserClaim, claim_id)).Active for claim_id in claim_ids] == [True, True]


# ---------------------------------------------------------------------------
# Claims of roles
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestRoleClaims:
    async def test_claim_is_given_normalised(self, service, unit_of_work, persisted, save_spy):
        response = await service.add_role_claim(unit_of_work, RoleClaimRequest(
            role_id=AppConstants.AdminRoleId, claim_type="Endpoint", claim_value="delete /API/users/"))

        assert isinstance(response, RoleClaimResponse)
        assert (response.role_id, response.claim_type, response.claim_value, response.active) == \
            (AppConstants.AdminRoleId, "endpoint", "DELETE /api/users", True)
        assert await _claims_of_role(persisted, AppConstants.AdminRoleId) == [("endpoint", "DELETE /api/users", True)]
        save_spy.assert_awaited_once()

    async def test_claim_the_role_has_is_a_conflict(self, service, unit_of_work, persisted, add_claim):
        await add_claim("DELETE /api/users", role_id=AppConstants.AdminRoleId)

        with pytest.raises(ConflictError, match="The role has these claims already"):
            await service.add_role_claim(unit_of_work, RoleClaimRequest(
                role_id=AppConstants.AdminRoleId, claim_type="endpoint", claim_value="DELETE /API/Users"))

        assert len(await _claims_of_role(persisted, AppConstants.AdminRoleId)) == 1

    async def test_claim_of_a_missing_role_is_not_found(self, service, unit_of_work, save_spy):
        with pytest.raises(NotFoundError):
            await service.add_role_claim(unit_of_work, RoleClaimRequest(
                role_id=MISSING_ROLE_ID, claim_type="endpoint", claim_value="GET /api/x"))

        save_spy.assert_not_awaited()

    async def test_several_claims_are_given_in_one_save(self, service, unit_of_work, persisted, save_spy):
        responses = await service.add_role_claims(unit_of_work, RoleClaimsRequest(
            role_id=AppConstants.StaffRoleId, claims=[_claim("GET /api/customers"), _claim("GET /api/staff")]))

        assert [response.claim_value for response in responses] == ["GET /api/customers", "GET /api/staff"]
        assert len(await _claims_of_role(persisted, AppConstants.StaffRoleId)) == 2
        save_spy.assert_awaited_once()

    async def test_one_claim_the_role_has_gives_none(self, service, unit_of_work, persisted, add_claim):
        await add_claim("GET /api/staff", role_id=AppConstants.StaffRoleId)

        with pytest.raises(ConflictError):
            await service.add_role_claims(unit_of_work, RoleClaimsRequest(
                role_id=AppConstants.StaffRoleId, claims=[_claim("GET /api/customers"), _claim("GET /api/staff")]))

        assert len(await _claims_of_role(persisted, AppConstants.StaffRoleId)) == 1

    async def test_claims_are_listed_by_type_and_value(self, service, unit_of_work, add_claim):
        for value in ("POST /api/staff", "GET /api/staff"):
            await add_claim(value, role_id=AppConstants.StaffRoleId)

        claims = await service.get_role_claims(unit_of_work, AppConstants.StaffRoleId)

        assert [claim.claim_value for claim in claims] == ["GET /api/staff", "POST /api/staff"]

    async def test_claims_of_a_missing_role_is_not_found(self, service, unit_of_work):
        with pytest.raises(NotFoundError):
            await service.get_role_claims(unit_of_work, MISSING_ROLE_ID)

    async def test_claim_is_edited_and_deleted(self, service, unit_of_work, persisted, add_claim):
        claim_id = await add_claim("GET /api/staff", role_id=AppConstants.StaffRoleId)

        response = await service.update_role_claim(unit_of_work, claim_id, _claim("GET /api/tellers"))
        assert (await persisted.get(RoleClaim, claim_id)).ClaimValue == response.claim_value == "GET /api/tellers"

        await service.delete_role_claim(unit_of_work, claim_id)
        assert await persisted.get(RoleClaim, claim_id) is None

    async def test_editing_a_claim_into_one_the_role_has_is_a_conflict(self, service, unit_of_work, persisted,
                                                                        add_claim):
        claim_id = await add_claim("GET /api/staff", role_id=AppConstants.StaffRoleId)
        await add_claim("GET /api/tellers", role_id=AppConstants.StaffRoleId)

        with pytest.raises(ConflictError):
            await service.update_role_claim(unit_of_work, claim_id, _claim("GET /api/tellers"))

        assert (await persisted.get(RoleClaim, claim_id)).ClaimValue == "GET /api/staff"

    async def test_claim_is_deactivated_and_activated(self, service, unit_of_work, persisted, add_claim):
        claim_id = await add_claim(role_id=AppConstants.StaffRoleId)

        assert await service.toggle_role_claim_active_status(unit_of_work, claim_id) is False
        assert await service.toggle_role_claim_active_status(unit_of_work, claim_id) is True
        assert (await persisted.get(RoleClaim, claim_id)).Active is True

    async def test_several_claims_are_deactivated_and_activated_in_one_save(self, service, unit_of_work, persisted,
                                                                           add_claim, save_spy):
        claim_ids = [await add_claim("GET /api/a", role_id=AppConstants.StaffRoleId),
                     await add_claim("GET /api/b", role_id=AppConstants.AdminRoleId)]

        deactivated = await service.deactivate_role_claims(unit_of_work, claim_ids)
        assert [response.active for response in deactivated] == [False, False]
        assert [(await persisted.get(RoleClaim, claim_id)).Active for claim_id in claim_ids] == [False, False]

        await service.activate_role_claims(unit_of_work, claim_ids)
        assert [(await persisted.get(RoleClaim, claim_id)).Active for claim_id in claim_ids] == [True, True]
        assert save_spy.await_count == 2

    async def test_missing_claim_deactivates_none(self, service, unit_of_work, persisted, add_claim):
        claim_id = await add_claim(role_id=AppConstants.StaffRoleId)

        with pytest.raises(NotFoundError, match="Role claims with Id"):
            await service.deactivate_role_claims(unit_of_work, [claim_id, MISSING_CLAIM_ID])

        assert (await persisted.get(RoleClaim, claim_id)).Active is True

    @pytest.mark.parametrize("operation", [
        lambda service, work: service.update_role_claim(work, MISSING_CLAIM_ID, _claim()),
        lambda service, work: service.delete_role_claim(work, MISSING_CLAIM_ID),
        lambda service, work: service.toggle_role_claim_active_status(work, MISSING_CLAIM_ID),
    ], ids=["update", "delete", "toggle"])
    async def test_missing_claim_is_not_found(self, service, unit_of_work, operation):
        with pytest.raises(NotFoundError, match="Role claim with Id"):
            await operation(service, unit_of_work)


# ---------------------------------------------------------------------------
# get_effective_user_claims
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestEffectiveUserClaims:
    async def test_claims_of_the_role_and_of_the_user_each_once(self, service, unit_of_work, bank, add_claim,
                                                                save_spy):
        await add_claim("GET /api/staff", role_id=AppConstants.StaffRoleId)
        await add_claim("GET /api/customers", role_id=AppConstants.StaffRoleId)
        await add_claim("GET /api/customers", user_id=bank.user_ids["Dee"])      # also the role's
        await add_claim("POST /api/transfers", user_id=bank.user_ids["Dee"])
        await add_claim("GET /api/admin", role_id=AppConstants.AdminRoleId)      # another role's

        claims = await service.get_effective_user_claims(unit_of_work, bank.user_ids["Dee"])

        assert all(isinstance(claim, ClaimResponse) for claim in claims)
        assert [(claim.claim_value, claim.from_role, claim.from_user) for claim in claims] == [
            ("GET /api/customers", True, True), ("GET /api/staff", True, False),
            ("POST /api/transfers", False, True)]
        save_spy.assert_not_awaited()

    async def test_inactive_claims_do_not_count(self, service, unit_of_work, bank, add_claim):
        await add_claim("GET /api/staff", role_id=AppConstants.StaffRoleId, active=False)
        await add_claim("POST /api/transfers", user_id=bank.user_ids["Dee"], active=False)
        await add_claim("GET /api/accounts", user_id=bank.user_ids["Dee"])

        claims = await service.get_effective_user_claims(unit_of_work, bank.user_ids["Dee"])

        assert [claim.claim_value for claim in claims] == ["GET /api/accounts"]

    async def test_claims_of_an_inactive_role_do_not_count(self, service, unit_of_work, bank, add_claim,
                                                           set_role_active):
        await add_claim("GET /api/staff", role_id=AppConstants.StaffRoleId)
        await add_claim("GET /api/accounts", user_id=bank.user_ids["Dee"])
        await set_role_active(AppConstants.StaffRoleId, False)

        claims = await service.get_effective_user_claims(unit_of_work, bank.user_ids["Dee"])

        assert [(claim.claim_value, claim.from_role) for claim in claims] == [("GET /api/accounts", False)]

    async def test_claims_of_an_inactive_user_role_do_not_count(self, service, unit_of_work, bank, add_claim,
                                                                session_factory):
        await add_claim("GET /api/staff", role_id=AppConstants.StaffRoleId)
        async with session_factory() as session:
            (await session.get(UserRole, bank.user_role_ids["Dee"])).Active = False
            await session.commit()

        assert await service.get_effective_user_claims(unit_of_work, bank.user_ids["Dee"]) == []

    async def test_user_without_a_role_has_its_own_claims(self, service, unit_of_work, roleless_user, add_claim):
        await add_claim("GET /api/accounts", user_id=roleless_user)

        claims = await service.get_effective_user_claims(unit_of_work, roleless_user)

        assert [(claim.claim_value, claim.from_role, claim.from_user) for claim in claims] == \
            [("GET /api/accounts", False, True)]

    async def test_missing_user_is_not_found(self, service, unit_of_work):
        with pytest.raises(NotFoundError):
            await service.get_effective_user_claims(unit_of_work, MISSING_USER_ID)


# ---------------------------------------------------------------------------
# Error messages
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_error_messages_do_not_contain_email_addresses(service, unit_of_work, bank, add_role):
    # The messages name roles, codes, claims and identifiers - never personal data.
    role_id = await add_role(active=False)
    failures = [
        service.add_user_to_role(unit_of_work, UserRoleRequest(user_id=bank.user_ids["Dee"], role_id=role_id)),
        service.change_user_role(unit_of_work, UserRoleChangeRequest(
            user_id=bank.user_ids["Dee"], role_id=AppConstants.StaffRoleId, new_role_id=role_id)),
        service.get_user_role(unit_of_work, MISSING_USER_ID),
    ]
    for failure in failures:
        with pytest.raises(ServiceError) as exc_info:
            await failure
        assert "@" not in exc_info.value.message
