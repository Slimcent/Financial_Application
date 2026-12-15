"""AccountTypeService (Services/Implementations/account_type_service.py), run through a unit of work on the SQLite test
database. The `bank` account types: Savings (1, SAVINGS) and Current (2, CURRENT), used by accounts, and Retirement
(3, RETIREMENT), unused."""
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio

from Models.Dtos.Request.account_type_create_request import AccountTypeCreateRequest
from Models.Dtos.Request.account_type_update_request import AccountTypeUpdateRequest
from Models.Dtos.Response.account_type_response import AccountTypeResponse
from Models.Entities import Account, AccountType
from Services.Exceptions.domain_exceptions import (BusinessRuleError, ConflictError, DeleteRestrictedError,
                                                   NotFoundError)
from Services.Implementations.account_type_service import AccountTypeService
from Services.Interfaces.i_account_type_service import IAccountTypeService
from tests.unit.Services.conftest import SERVICE_TEST_MARKS
from tests.unit.Services.service_contract import assert_implements, assert_takes_the_unit_of_work_first, operations

pytestmark = SERVICE_TEST_MARKS

MISSING_ACCOUNT_TYPE_ID = 99


@pytest_asyncio.fixture
async def retirement_account(session_factory, bank):
    """An account of the Retirement account type (not seeded), committed: the account type is in use."""
    async with session_factory() as session:
        session.add(Account(UserId=bank.user_ids["Ada"], AccountTypeId=3, AccountNumber="2300000001"))
        await session.commit()


# ---------------------------------------------------------------------------
# Contract
# ---------------------------------------------------------------------------

def test_implements_its_interface():
    assert_implements(AccountTypeService, IAccountTypeService)


@pytest.mark.parametrize("name", operations(IAccountTypeService))
def test_every_operation_takes_the_callers_unit_of_work(name):
    assert_takes_the_unit_of_work_first(AccountTypeService, IAccountTypeService, name)


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestGetAccountTypes:
    async def test_get_all_returns_every_account_type_by_id(self, account_type_service, unit_of_work, save_spy):
        account_types = await account_type_service.get_all_account_types(unit_of_work)

        assert all(isinstance(account_type, AccountTypeResponse) for account_type in account_types)
        assert [(item.account_type_id, item.code, item.name) for item in account_types] == \
            [(1, "SAVINGS", "Savings"), (2, "CURRENT", "Current"), (3, "RETIREMENT", "Retirement")]
        save_spy.assert_not_awaited()

    async def test_get_by_id(self, account_type_service, unit_of_work):
        response = await account_type_service.get_account_type_by_id(unit_of_work, 2)

        assert (response.account_type_id, response.code, response.name) == (2, "CURRENT", "Current")

    async def test_missing_account_type_is_not_found(self, account_type_service, unit_of_work):
        with pytest.raises(NotFoundError, match=f"Id {MISSING_ACCOUNT_TYPE_ID}"):
            await account_type_service.get_account_type_by_id(unit_of_work, MISSING_ACCOUNT_TYPE_ID)


# ---------------------------------------------------------------------------
# add_account_type
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestAddAccountType:
    async def test_adds_the_account_type_and_returns_its_new_id(self, account_type_service, unit_of_work, persisted,
                                                                save_spy):
        response = await account_type_service.add_account_type(
            unit_of_work, AccountTypeCreateRequest(code="fixed_deposit", name="Fixed Deposit"))

        assert (response.account_type_id, response.code, response.name) == (4, "FIXED_DEPOSIT", "Fixed Deposit")
        stored = await persisted.get(AccountType, 4)
        assert (stored.Code, stored.Type) == ("FIXED_DEPOSIT", "Fixed Deposit")
        save_spy.assert_awaited_once()

    async def test_name_in_use_is_a_conflict(self, account_type_service, unit_of_work, persisted, save_spy):
        with pytest.raises(ConflictError, match="'Savings' already exists"):
            await account_type_service.add_account_type(unit_of_work,
                                                        AccountTypeCreateRequest(code="SAVINGS_2", name="Savings"))

        assert await persisted.count(AccountType) == 3
        save_spy.assert_not_awaited()

    async def test_code_in_use_is_a_conflict(self, account_type_service, unit_of_work, persisted, save_spy):
        with pytest.raises(ConflictError, match="code 'SAVINGS' is already in use"):
            await account_type_service.add_account_type(unit_of_work,
                                                        AccountTypeCreateRequest(code="SAVINGS", name="Savings Plus"))

        assert await persisted.count(AccountType) == 3
        save_spy.assert_not_awaited()

    @pytest.mark.parametrize("code, name, message", [("FIXED_DEPOSIT", "Current", "'Current' already exists"),
                                                      ("CURRENT", "Fixed Deposit", "code 'CURRENT' is already in use")],
                             ids=["name", "code"])
    async def test_name_or_code_taken_between_the_check_and_the_save_is_a_conflict(
            self, account_type_service, unit_of_work, persisted, monkeypatch, code, name, message):
        monkeypatch.setattr(unit_of_work.account_types, "exists_async", AsyncMock(return_value=False))

        with pytest.raises(ConflictError, match=message) as exc_info:
            await account_type_service.add_account_type(unit_of_work, AccountTypeCreateRequest(code=code, name=name))

        assert type(exc_info.value.__cause__).__name__ == "IntegrityError"
        assert await persisted.count(AccountType) == 3


# ---------------------------------------------------------------------------
# update_account_type
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestUpdateAccountType:
    async def test_renames_the_account_type(self, account_type_service, unit_of_work, persisted, save_spy):
        response = await account_type_service.update_account_type(unit_of_work, 3,
                                                                   AccountTypeUpdateRequest(name="Pension"))

        assert (response.account_type_id, response.name) == (3, "Pension")
        assert (await persisted.get(AccountType, 3)).Type == "Pension"
        save_spy.assert_awaited_once()

    async def test_renaming_keeps_the_code(self, account_type_service, unit_of_work, persisted):
        # The code is the account type's stable identifier (the seeding recognises its rows by it).
        response = await account_type_service.update_account_type(unit_of_work, 1,
                                                                   AccountTypeUpdateRequest(name="Savings Plus"))

        assert (response.code, response.name) == ("SAVINGS", "Savings Plus")
        assert (await persisted.get(AccountType, 1)).Code == "SAVINGS"

    async def test_keeping_the_own_name_is_allowed(self, account_type_service, unit_of_work):
        response = await account_type_service.update_account_type(unit_of_work, 3,
                                                                  AccountTypeUpdateRequest(name="Retirement"))

        assert response.name == "Retirement"

    async def test_name_of_another_account_type_is_a_conflict(self, account_type_service, unit_of_work, persisted,
                                                              save_spy):
        with pytest.raises(ConflictError):
            await account_type_service.update_account_type(unit_of_work, 3, AccountTypeUpdateRequest(name="Savings"))

        assert (await persisted.get(AccountType, 3)).Type == "Retirement"
        save_spy.assert_not_awaited()

    async def test_missing_account_type_is_not_found(self, account_type_service, unit_of_work, save_spy):
        with pytest.raises(NotFoundError):
            await account_type_service.update_account_type(unit_of_work, MISSING_ACCOUNT_TYPE_ID,
                                                           AccountTypeUpdateRequest(name="Pension"))

        save_spy.assert_not_awaited()


# ---------------------------------------------------------------------------
# delete_account_type
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestDeleteAccountType:
    async def test_deletes_an_unused_account_type(self, account_type_service, unit_of_work, persisted, save_spy):
        await account_type_service.delete_account_type(unit_of_work, 3)

        assert await persisted.get(AccountType, 3) is None
        save_spy.assert_awaited_once()

    @pytest.mark.parametrize("account_type_id, name", [(1, "Savings"), (2, "Current")])
    async def test_seeded_account_type_cannot_be_deleted(self, account_type_service, unit_of_work, persisted,
                                                         account_type_id, name, save_spy):
        # The seed adds Savings and Current (codes SAVINGS, CURRENT); the application relies on them.
        with pytest.raises(BusinessRuleError, match=f"'{name}' is one of the application's own account types"):
            await account_type_service.delete_account_type(unit_of_work, account_type_id)

        assert await persisted.get(AccountType, account_type_id) is not None
        save_spy.assert_not_awaited()

    async def test_seeded_account_type_is_recognised_by_its_code_after_a_rename(self, account_type_service,
                                                                                unit_of_work, persisted):
        await account_type_service.update_account_type(unit_of_work, 1, AccountTypeUpdateRequest(name="Savings Plus"))

        with pytest.raises(BusinessRuleError, match="'Savings Plus' is one of the application's own account types"):
            await account_type_service.delete_account_type(unit_of_work, 1)

        assert await persisted.get(AccountType, 1) is not None

    async def test_account_type_used_by_accounts_is_restricted(self, account_type_service, unit_of_work, persisted,
                                                               retirement_account, save_spy):
        with pytest.raises(DeleteRestrictedError, match="'Retirement' is used by accounts"):
            await account_type_service.delete_account_type(unit_of_work, 3)

        assert await persisted.get(AccountType, 3) is not None
        save_spy.assert_not_awaited()

    async def test_account_type_used_meanwhile_is_restricted(self, account_type_service, unit_of_work, persisted,
                                                             retirement_account, monkeypatch):
        # The "in use" check passes, but the foreign key of the accounts refuses the delete.
        monkeypatch.setattr(unit_of_work.accounts, "exists_async", AsyncMock(return_value=False))

        with pytest.raises(DeleteRestrictedError):
            await account_type_service.delete_account_type(unit_of_work, 3)

        assert await persisted.get(AccountType, 3) is not None

    async def test_missing_account_type_is_not_found(self, account_type_service, unit_of_work):
        with pytest.raises(NotFoundError):
            await account_type_service.delete_account_type(unit_of_work, MISSING_ACCOUNT_TYPE_ID)
