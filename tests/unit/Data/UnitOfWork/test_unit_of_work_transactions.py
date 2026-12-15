"""UnitOfWork transactions (Data/Implementations/unit_of_work.py): begin_transaction_async(), commit_transaction_async()
and rollback_transaction_async(), how the repository operations behave inside a transaction, and that
save_changes_async() and save_async() still commit at once outside a transaction. Runs on SQLite.

Every test gets its own isolated in-memory database holding the rows described in tests/unit/Data/conftest.py
(`bank`); `persisted` reads what is committed, through a connection of its own. `recording_factory` sessions record the
commit / rollback / close / invalidate calls the unit of work makes, so a test can tell what was committed when.

SQLite locks a table that another connection has written to but not committed: `persisted` therefore reads only when
the unit of work holds no uncommitted writes (before the transaction, or after it was committed or rolled back).
"""
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from decimal import Decimal

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError

from Data.Implementations.unit_of_work import UnitOfWork
from Data.Interfaces.i_unit_of_work import SaveChangesResult
from Models.Entities import Account, AccountType, Customer, Role, Transaction, User, UserRole
from tests.unit.Data.conftest import ROLES, make_role

# SQLAlchemy warnings point at ORM misuse (e.g. an object that will not be saved), so they fail the tests; only
# SQLite's note that it stores DECIMAL as a floating point number is expected.
pytestmark = [pytest.mark.asyncio,
              pytest.mark.filterwarnings("error::sqlalchemy.exc.SAWarning"),
              pytest.mark.filterwarnings("ignore:Dialect sqlite\\+aiosqlite does \\*not\\* support Decimal")]

SEEDED_ROLES = len(ROLES)
TRANSFER_REFERENCE = uuid.UUID("01900000-0000-7000-8000-000000000001")

# Operations that fail inside a transaction: the database refuses them.
FAILING_OPERATIONS = [
    pytest.param(lambda unit_of_work, bank: _save_duplicate_role(unit_of_work), id="save_changes_async"),
    pytest.param(lambda unit_of_work, bank: unit_of_work.roles.add_single_async(make_role("Customer")),
                 id="add_single_async"),
    pytest.param(lambda unit_of_work, bank: unit_of_work.roles.save_async(make_role("Staff")), id="save_async"),
    pytest.param(lambda unit_of_work, bank: unit_of_work.accounts.update_range_async(
        Account.Id == bank.account_id("2600000005"), values={"Balance": Decimal("-1.00")}),
        id="update_range_async"),  # CHECK Balance >= 0
    pytest.param(lambda unit_of_work, bank: unit_of_work.accounts.delete_range_async(Account.Balance >= 100),
                 id="delete_range_async"),  # accounts with transactions: ON DELETE RESTRICT
]


async def _save_duplicate_role(unit_of_work):
    unit_of_work.roles.add_single(make_role("Customer"))  # the name is taken
    await unit_of_work.save_changes_async()


async def _balance(persisted, bank, number):
    return (await persisted.get(Account, bank.account_id(number))).Balance


async def _write_to_several_tables(unit_of_work, bank, new_role):
    """A staged add saved with save_changes_async(), _async add / update / delete, save_async and a staged change
    left for the commit: Roles, Accounts and Users. Returns the names of the two roles it adds."""
    saved_role = unit_of_work.roles.add_single(new_role())
    await unit_of_work.save_changes_async()
    async_role = await unit_of_work.roles.add_single_async(new_role())
    await unit_of_work.accounts.update_range_async(Account.Id == bank.account_id("2600000001"),
                                                   values={"Balance": Account.Balance + 5})
    await unit_of_work.accounts.delete_by_id_async(bank.account_id("2600000004"))
    user = await unit_of_work.users.get_by_id_async(bank.user_ids["Ben"])
    user.FirstName = "Benedict"
    await unit_of_work.users.save_async(user)
    unit_of_work.accounts.update_range(Account.Id == bank.account_id("2600000002"), values={"Balance": Decimal("0.00")})
    return saved_role.Name, async_role.Name


async def _assert_several_tables_written(persisted, bank, role_names):
    for name in role_names:
        assert await persisted.count(Role, Role.Name == name) == 1
    assert await _balance(persisted, bank, "2600000001") == Decimal("105.00")
    assert await _balance(persisted, bank, "2600000002") == Decimal("0.00")
    assert await persisted.get(Account, bank.account_id("2600000004")) is None
    assert (await persisted.get(User, bank.user_ids["Ben"])).FirstName == "Benedict"


async def _assert_several_tables_untouched(persisted, bank):
    assert await persisted.count(Role) == SEEDED_ROLES
    assert await _balance(persisted, bank, "2600000001") == Decimal("100.00")
    assert await _balance(persisted, bank, "2600000002") == Decimal("50.00")
    assert await persisted.get(Account, bank.account_id("2600000004")) is not None
    assert (await persisted.get(User, bank.user_ids["Ben"])).FirstName == "Ben"


# ---------------------------------------------------------------------------
# begin_transaction_async
# ---------------------------------------------------------------------------

class TestBeginTransaction:
    async def test_every_operation_of_the_transaction_runs_on_one_connection_until_it_ends(self, unit_of_work,
                                                                                          engine, bank, new_role):
        await unit_of_work.begin_transaction_async()
        assert engine.pool.checkedout() == 1  # the transaction's connection, from the start

        await unit_of_work.roles.add_single_async(new_role())  # outside a transaction this would release it
        unit_of_work.roles.add_single(new_role())
        await unit_of_work.save_changes_async()
        await unit_of_work.accounts.get_range_async(for_update=True)
        assert engine.pool.checkedout() == 1

        await unit_of_work.commit_transaction_async()
        assert engine.pool.checkedout() == 0

    async def test_transactions_are_not_nested_and_the_first_stays_usable(self, unit_of_work, persisted, new_role):
        await unit_of_work.begin_transaction_async()
        role = await unit_of_work.roles.add_single_async(new_role())

        with pytest.raises(RuntimeError, match="not nested"):
            await unit_of_work.begin_transaction_async()

        await unit_of_work.commit_transaction_async()
        assert await persisted.count(Role, Role.Name == role.Name) == 1

    async def test_transaction_begun_after_a_read_continues_its_database_transaction(self, recording_factory,
                                                                                    engine, bank, persisted):
        async with UnitOfWork(recording_factory) as unit_of_work:
            account = await unit_of_work.accounts.get_by_id_async(bank.account_id("2600000001"), for_update=True)
            session = recording_factory.sessions[0]
            connection = (await session.connection()).sync_connection

            await unit_of_work.begin_transaction_async()
            unit_of_work.accounts.update_single(account, {"Balance": account.Balance + 5})
            await unit_of_work.save_changes_async()
            await unit_of_work.roles.add_single_async(make_role("Auditor"))

            # the read's connection (and its row lock) is the transaction's: nothing was committed or rolled back
            assert (await session.connection()).sync_connection is connection
            assert session.calls == []
            await unit_of_work.commit_transaction_async()

        assert session.calls == ["commit", "close"]
        assert await _balance(persisted, bank, "2600000001") == Decimal("105.00")
        assert await persisted.count(Role, Role.Name == "Auditor") == 1

    async def test_entity_read_before_the_transaction_is_restored_when_it_is_rolled_back(self, unit_of_work, bank,
                                                                                        persisted):
        account = await unit_of_work.accounts.get_by_id_async(bank.account_id("2600000001"), includes=["user"])
        await unit_of_work.begin_transaction_async()
        unit_of_work.accounts.update_single(account, {"Balance": Decimal("1.00")})
        await unit_of_work.save_changes_async()

        await unit_of_work.rollback_transaction_async()

        assert (account.Balance, account.user.FirstName) == (Decimal("100.00"), "Ada")
        assert await _balance(persisted, bank, "2600000001") == Decimal("100.00")

    async def test_changes_staged_before_begin_are_committed_with_the_transaction(self, unit_of_work, bank, persisted,
                                                                                 new_role):
        account = await unit_of_work.accounts.get_by_id_async(bank.account_id("2600000001"))
        unit_of_work.accounts.update_single(account, {"Balance": Decimal("1.00")})
        role = unit_of_work.roles.add_single(new_role())
        unit_of_work.accounts.delete_by_id(bank.account_id("2600000004"))

        await unit_of_work.begin_transaction_async()
        await unit_of_work.commit_transaction_async()

        assert await _balance(persisted, bank, "2600000001") == Decimal("1.00")
        assert await persisted.count(Role, Role.Name == role.Name) == 1
        assert await persisted.get(Account, bank.account_id("2600000004")) is None

    async def test_changes_staged_before_begin_are_discarded_when_it_is_rolled_back(self, unit_of_work, bank,
                                                                                   persisted, new_role):
        account = await unit_of_work.accounts.get_by_id_async(bank.account_id("2600000001"))
        unit_of_work.accounts.update_single(account, {"Balance": Decimal("1.00")})
        role = unit_of_work.roles.add_single(new_role())

        await unit_of_work.begin_transaction_async()
        await unit_of_work.save_changes_async()  # written into the transaction
        await unit_of_work.rollback_transaction_async()

        assert account.Balance == Decimal("100.00")
        assert await unit_of_work.save_changes_async() == SaveChangesResult()
        assert await _balance(persisted, bank, "2600000001") == Decimal("100.00")
        assert await persisted.count(Role, Role.Name == role.Name) == 0

    async def test_transaction_begun_after_a_committed_async_operation_does_not_undo_it(self, unit_of_work,
                                                                                       persisted, new_role):
        committed = await unit_of_work.roles.add_single_async(new_role())  # no transaction: committed at once

        await unit_of_work.begin_transaction_async()
        undone = await unit_of_work.roles.add_single_async(new_role())
        await unit_of_work.rollback_transaction_async()

        assert await persisted.count(Role, Role.Name == committed.Name) == 1
        assert await persisted.count(Role, Role.Name == undone.Name) == 0

    async def test_transaction_can_begin_after_a_failed_save(self, unit_of_work, persisted, new_role):
        unit_of_work.roles.add_single(make_role("Customer"))
        with pytest.raises(IntegrityError):
            await unit_of_work.save_changes_async()

        await unit_of_work.begin_transaction_async()
        role = await unit_of_work.roles.add_single_async(new_role())
        await unit_of_work.commit_transaction_async()

        assert await persisted.count(Role, Role.Name == role.Name) == 1


# ---------------------------------------------------------------------------
# commit_transaction_async
# ---------------------------------------------------------------------------

class TestCommitTransaction:
    async def test_every_write_of_the_transaction_is_committed_by_one_commit(self, recording_factory, bank,
                                                                            persisted, new_role):
        async with UnitOfWork(recording_factory) as unit_of_work:
            await unit_of_work.begin_transaction_async()
            role_names = await _write_to_several_tables(unit_of_work, bank, new_role)
            session = recording_factory.sessions[0]
            assert session.calls == []  # nothing committed yet

            await unit_of_work.commit_transaction_async()
            assert session.calls == ["commit"]

        await _assert_several_tables_written(persisted, bank, role_names)

    async def test_commit_writes_the_changes_that_are_still_staged(self, unit_of_work, bank, persisted, new_role):
        await unit_of_work.begin_transaction_async()
        role = unit_of_work.roles.add_single(new_role())
        account = await unit_of_work.accounts.get_by_id_async(bank.account_id("2600000001"))
        unit_of_work.accounts.update_single(account, {"Balance": Decimal("1.00")})
        unit_of_work.accounts.update_range(Account.Id == bank.account_id("2600000003"),
                                           values={"Balance": Account.Balance + 5})
        unit_of_work.accounts.delete_by_id(bank.account_id("2600000004"))

        await unit_of_work.commit_transaction_async()

        assert await persisted.count(Role, Role.Name == role.Name) == 1
        assert await _balance(persisted, bank, "2600000001") == Decimal("1.00")
        assert await _balance(persisted, bank, "2600000003") == Decimal("205.00")
        assert await persisted.get(Account, bank.account_id("2600000004")) is None
        assert await unit_of_work.save_changes_async() == SaveChangesResult()  # nothing left staged

    async def test_save_changes_inside_a_transaction_reports_what_it_wrote(self, unit_of_work, bank, new_role):
        await unit_of_work.begin_transaction_async()
        unit_of_work.roles.add_single(new_role())
        account = await unit_of_work.accounts.get_by_id_async(bank.account_id("2600000001"))
        unit_of_work.accounts.update_single(account, {"Balance": Decimal("1.00")})
        unit_of_work.accounts.delete_by_id(bank.account_id("2600000004"))
        unit_of_work.accounts.delete_by_id(uuid.UUID(int=7))

        result = await unit_of_work.save_changes_async()

        assert result == SaveChangesResult(added=1, updated=1, deleted=1, not_found=(("Account", uuid.UUID(int=7)),))
        await unit_of_work.commit_transaction_async()

    async def test_keys_written_in_the_transaction_can_be_used_by_its_later_operations(self, unit_of_work, bank,
                                                                                      persisted):
        await unit_of_work.begin_transaction_async()
        user = await unit_of_work.users.add_single_async(User(LastName="Okoro", FirstName="Eve", Email="eve@example.com",
                                                              UserTypeId=bank.user_type_ids["Customer"],
                                                              Password="hash"))
        assert user.Id is not None
        unit_of_work.customers.add_single(Customer(UserId=user.Id, Address="Eve Street"))

        await unit_of_work.commit_transaction_async()

        assert (await persisted.get(User, user.Id)).Email == "eve@example.com"
        assert await persisted.count(Customer, Customer.UserId == user.Id) == 1

    async def test_entities_stay_tracked_with_their_values_after_the_commit(self, unit_of_work, bank, new_role):
        await unit_of_work.begin_transaction_async()
        role = unit_of_work.roles.add_single(new_role())
        account = await unit_of_work.accounts.get_by_id_async(bank.account_id("2600000001"), includes=["user"])
        unit_of_work.accounts.update_single(account, {"Balance": Decimal("1.00")})

        await unit_of_work.commit_transaction_async()

        assert inspect(role).persistent
        assert await unit_of_work.roles.get_by_id_async(role.Id) is role
        assert (account.Balance, account.user.FirstName) == (Decimal("1.00"), "Ada")

    async def test_committing_a_transaction_without_writes_changes_nothing(self, recording_factory, bank, persisted):
        async with UnitOfWork(recording_factory) as unit_of_work:
            await unit_of_work.begin_transaction_async()
            await unit_of_work.commit_transaction_async()

        assert recording_factory.sessions[0].calls == ["commit", "close"]
        await _assert_several_tables_untouched(persisted, bank)

    async def test_commit_ends_the_transaction_and_releases_its_connection(self, unit_of_work, engine, new_role):
        await unit_of_work.begin_transaction_async()
        await unit_of_work.roles.add_single_async(new_role())

        await unit_of_work.commit_transaction_async()

        assert engine.pool.checkedout() == 0
        with pytest.raises(RuntimeError, match="no transaction"):
            await unit_of_work.commit_transaction_async()
        with pytest.raises(RuntimeError, match="no transaction"):
            await unit_of_work.rollback_transaction_async()

    async def test_next_transaction_rolls_back_to_what_the_previous_one_committed(self, unit_of_work, bank,
                                                                                 persisted):
        account = await unit_of_work.accounts.get_by_id_async(bank.account_id("2600000001"))
        await unit_of_work.begin_transaction_async()
        unit_of_work.accounts.update_single(account, {"Balance": Decimal("150.00")})
        await unit_of_work.commit_transaction_async()

        await unit_of_work.begin_transaction_async()
        unit_of_work.accounts.update_single(account, {"Balance": Decimal("175.00")})
        await unit_of_work.save_changes_async()
        await unit_of_work.rollback_transaction_async()

        assert account.Balance == Decimal("150.00")
        assert await _balance(persisted, bank, "2600000001") == Decimal("150.00")


# ---------------------------------------------------------------------------
# rollback_transaction_async
# ---------------------------------------------------------------------------

class TestRollbackTransaction:
    async def test_every_write_of_the_transaction_is_undone(self, recording_factory, bank, persisted, new_role):
        async with UnitOfWork(recording_factory) as unit_of_work:
            await unit_of_work.begin_transaction_async()
            await _write_to_several_tables(unit_of_work, bank, new_role)

            await unit_of_work.rollback_transaction_async()
            assert recording_factory.sessions[0].calls == ["rollback"]

        await _assert_several_tables_untouched(persisted, bank)

    async def test_entities_tracked_when_it_began_get_back_the_values_they_had(self, unit_of_work, bank):
        account = await unit_of_work.accounts.get_by_id_async(bank.account_id("2600000001"), includes=["user"])
        await unit_of_work.begin_transaction_async()
        unit_of_work.accounts.update_single(account, {"Balance": Decimal("1.00")})
        await unit_of_work.save_changes_async()
        await unit_of_work.users.update_single_async(account.user, {"FirstName": "Adaeze"})
        unit_of_work.accounts.update_single(account, {"AccountNumber": "2699999999"})  # still staged

        await unit_of_work.rollback_transaction_async()

        assert (account.Balance, account.AccountNumber) == (Decimal("100.00"), "2600000001")
        assert account.user.FirstName == "Ada"

    async def test_entities_loaded_in_the_transaction_get_back_the_values_they_were_loaded_with(self, unit_of_work,
                                                                                               bank):
        await unit_of_work.begin_transaction_async()
        account = await unit_of_work.accounts.get_by_id_async(bank.account_id("2600000003"), includes=["user"])
        unit_of_work.accounts.update_single(account, {"Balance": Decimal("2.00")})
        await unit_of_work.save_changes_async()
        await unit_of_work.accounts.update_single_async(account, {"Balance": Decimal("3.00")})

        await unit_of_work.rollback_transaction_async()

        assert (account.Balance, account.user.FirstName) == (Decimal("200.00"), "Ben")

    async def test_relationships_of_entities_tracked_when_it_began_are_restored(self, unit_of_work, bank, persisted):
        user = await unit_of_work.users.get_by_id_async(bank.user_ids["Cy"], includes=["accounts"])
        await unit_of_work.begin_transaction_async()
        unit_of_work.accounts.add_single(Account(user=user, AccountTypeId=bank.account_type_ids["Current"],
                                                 AccountNumber="2799999999", Balance=Decimal("0.00")))
        await unit_of_work.save_changes_async()
        assert len(user.accounts) == 2

        await unit_of_work.rollback_transaction_async()

        assert [account.AccountNumber for account in user.accounts] == ["2600000004"]
        assert await persisted.count(Account, Account.AccountNumber == "2799999999") == 0

    async def test_entities_added_in_the_transaction_are_no_longer_tracked_but_stay_readable(self, unit_of_work,
                                                                                            persisted, new_role):
        await unit_of_work.begin_transaction_async()
        saved = unit_of_work.roles.add_single(new_role())
        await unit_of_work.save_changes_async()
        written = await unit_of_work.roles.add_single_async(new_role())

        await unit_of_work.rollback_transaction_async()

        for role in (saved, written):
            assert inspect(role).transient
            assert role.Name.startswith("Role ")
            assert await unit_of_work.roles.get_single_async(Role.Name == role.Name) is None
            assert await persisted.count(Role, Role.Name == role.Name) == 0

    @pytest.mark.parametrize("insert", [
        pytest.param(lambda unit_of_work, role: unit_of_work.roles.add_single_async(role), id="add_single_async"),
        pytest.param(lambda unit_of_work, role: unit_of_work.roles.add_range_async([role]), id="add_range_async"),
        pytest.param(lambda unit_of_work, role: unit_of_work.roles.save_async(role), id="save_async"),
        pytest.param(lambda unit_of_work, role: _stage_then_add_async(unit_of_work, role),
                     id="staged-then-add_single_async"),
    ])
    async def test_entities_inserted_by_async_operations_are_new_again_and_can_be_added_once_more(
            self, unit_of_work, persisted, new_role, insert):
        await unit_of_work.begin_transaction_async()
        role = new_role()
        await insert(unit_of_work, role)
        assert role.Id is not None

        await unit_of_work.rollback_transaction_async()

        # the row is gone, so the entity is new again (not an existing row the unit of work would update)
        assert inspect(role).transient
        assert await unit_of_work.roles.get_single_async(Role.Name == role.Name) is None
        assert await persisted.count(Role, Role.Name == role.Name) == 0
        unit_of_work.roles.add_single(role)
        await unit_of_work.save_changes_async()
        assert await persisted.count(Role, Role.Name == role.Name) == 1

    async def test_entity_saved_over_an_existing_row_stays_an_existing_row(self, unit_of_work, bank, persisted):
        account_type_id = bank.account_type_ids["Current"]
        await unit_of_work.begin_transaction_async()
        entity = await unit_of_work.account_types.save_async(AccountType(Id=account_type_id, Code="CHECKING", Type="Checking"))

        await unit_of_work.rollback_transaction_async()

        assert inspect(entity).key is not None  # the row exists: the entity still represents it
        assert (await persisted.get(AccountType, account_type_id)).Type == "Current"

    @pytest.mark.parametrize("loaded_before_begin", [True, False], ids=["loaded-before-begin", "loaded-in-transaction"])
    @pytest.mark.parametrize("delete", [
        pytest.param(lambda unit_of_work, account: _delete_and_save(unit_of_work, account), id="delete_single"),
        pytest.param(lambda unit_of_work, account: unit_of_work.accounts.delete_single_async(account),
                     id="delete_single_async"),
    ])
    async def test_entities_deleted_in_the_transaction_are_tracked_again(self, unit_of_work, bank, persisted,
                                                                         loaded_before_begin, delete):
        account_id = bank.account_id("2600000004")
        if loaded_before_begin:
            account = await unit_of_work.accounts.get_by_id_async(account_id, includes=["user"])
            await unit_of_work.begin_transaction_async()
        else:
            await unit_of_work.begin_transaction_async()
            account = await unit_of_work.accounts.get_by_id_async(account_id, includes=["user"])
        await delete(unit_of_work, account)

        await unit_of_work.rollback_transaction_async()

        assert inspect(account).persistent
        assert (account.AccountNumber, account.Balance) == ("2600000004", Decimal("0.00"))
        assert await unit_of_work.accounts.get_by_id_async(account_id) is account
        assert await persisted.get(Account, account_id) is not None

    async def test_staged_changes_are_discarded(self, unit_of_work, bank, persisted, new_role):
        await unit_of_work.begin_transaction_async()
        role = unit_of_work.roles.add_single(new_role())
        unit_of_work.accounts.delete_by_id(bank.account_id("2600000004"))

        await unit_of_work.rollback_transaction_async()

        assert await unit_of_work.save_changes_async() == SaveChangesResult()
        assert await persisted.count(Role, Role.Name == role.Name) == 0
        assert await persisted.get(Account, bank.account_id("2600000004")) is not None

    async def test_rollback_ends_the_transaction_and_releases_its_connection(self, unit_of_work, engine, new_role):
        await unit_of_work.begin_transaction_async()
        await unit_of_work.roles.add_single_async(new_role())

        await unit_of_work.rollback_transaction_async()

        assert engine.pool.checkedout() == 0
        with pytest.raises(RuntimeError, match="no transaction"):
            await unit_of_work.rollback_transaction_async()
        with pytest.raises(RuntimeError, match="no transaction"):
            await unit_of_work.commit_transaction_async()

    async def test_unit_of_work_is_usable_after_a_rollback(self, recording_factory, persisted, new_role):
        async with UnitOfWork(recording_factory) as unit_of_work:
            await unit_of_work.begin_transaction_async()
            await unit_of_work.roles.add_single_async(new_role())
            await unit_of_work.rollback_transaction_async()

            saved = unit_of_work.roles.add_single(new_role())
            await unit_of_work.save_changes_async()  # no transaction: committed at once
            await unit_of_work.begin_transaction_async()
            committed = await unit_of_work.roles.add_single_async(new_role())
            await unit_of_work.commit_transaction_async()

        assert recording_factory.sessions[0].calls == ["rollback", "commit", "commit", "close"]
        assert await persisted.count(Role) == SEEDED_ROLES + 2
        assert await persisted.count(Role, Role.Name.in_([saved.Name, committed.Name])) == 2


async def _delete_and_save(unit_of_work, account):
    unit_of_work.accounts.delete_single(account)
    await unit_of_work.save_changes_async()


async def _stage_then_add_async(unit_of_work, role):
    unit_of_work.roles.add_single(role)
    await unit_of_work.roles.add_single_async(role)  # inserted at once; tracked from now on


# ---------------------------------------------------------------------------
# A repository operation fails inside the transaction
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("failing_operation", FAILING_OPERATIONS)
class TestFailureInsideTransaction:
    async def test_failed_operation_rolls_back_the_whole_transaction(self, unit_of_work, bank, persisted, new_role,
                                                                     failing_operation):
        await unit_of_work.begin_transaction_async()
        await _write_to_several_tables(unit_of_work, bank, new_role)
        await unit_of_work.save_changes_async()

        with pytest.raises(IntegrityError):
            await failing_operation(unit_of_work, bank)

        await _assert_several_tables_untouched(persisted, bank)  # the database rolled back at once

    async def test_transaction_cannot_be_committed_after_a_failure_and_nothing_is_committed(
            self, recording_factory, bank, persisted, new_role, failing_operation):
        async with UnitOfWork(recording_factory) as unit_of_work:
            await unit_of_work.begin_transaction_async()
            await _write_to_several_tables(unit_of_work, bank, new_role)
            with pytest.raises(IntegrityError):
                await failing_operation(unit_of_work, bank)
            # writes after the failure cannot be committed either
            late = await unit_of_work.roles.add_single_async(new_role())
            unit_of_work.roles.add_single(new_role())
            await unit_of_work.save_changes_async()

            with pytest.raises(RuntimeError, match="rolled back inside"):
                await unit_of_work.commit_transaction_async()

            # the transaction has ended
            with pytest.raises(RuntimeError, match="no transaction"):
                await unit_of_work.commit_transaction_async()

        assert "commit" not in recording_factory.sessions[0].calls
        await _assert_several_tables_untouched(persisted, bank)
        assert await persisted.count(Role, Role.Name == late.Name) == 0

    async def test_failed_transaction_can_be_rolled_back_and_the_entities_get_their_values_back(
            self, unit_of_work, bank, persisted, failing_operation):
        account = await unit_of_work.accounts.get_by_id_async(bank.account_id("2600000001"), includes=["user"])
        await unit_of_work.begin_transaction_async()
        unit_of_work.accounts.update_single(account, {"Balance": Decimal("1.00")})
        await unit_of_work.save_changes_async()
        with pytest.raises(IntegrityError):
            await failing_operation(unit_of_work, bank)

        await unit_of_work.rollback_transaction_async()

        assert (account.Balance, account.user.FirstName) == (Decimal("100.00"), "Ada")
        assert await _balance(persisted, bank, "2600000001") == Decimal("100.00")

    async def test_unit_of_work_is_usable_after_a_failed_transaction(self, unit_of_work, bank, persisted, new_role,
                                                                     failing_operation):
        await unit_of_work.begin_transaction_async()
        with pytest.raises(IntegrityError):
            await failing_operation(unit_of_work, bank)
        await unit_of_work.rollback_transaction_async()

        await unit_of_work.begin_transaction_async()
        role = await unit_of_work.roles.add_single_async(new_role())
        await unit_of_work.commit_transaction_async()

        assert await persisted.count(Role, Role.Name == role.Name) == 1


class TestRollbackAsyncInsideTransaction:
    async def test_rollback_async_rolls_the_transaction_back_and_it_cannot_be_committed(self, unit_of_work, bank,
                                                                                       persisted, new_role):
        await unit_of_work.begin_transaction_async()
        await _write_to_several_tables(unit_of_work, bank, new_role)

        await unit_of_work.rollback_async()

        with pytest.raises(RuntimeError, match="rolled back inside"):
            await unit_of_work.commit_transaction_async()
        await _assert_several_tables_untouched(persisted, bank)


# ---------------------------------------------------------------------------
# The commit fails
# ---------------------------------------------------------------------------

class TestFailedCommit:
    async def test_write_refused_at_the_commit_undoes_the_whole_transaction(self, unit_of_work, bank, persisted,
                                                                            new_role, failing_trigger):
        await failing_trigger("BEFORE INSERT ON Transactions")
        account = await unit_of_work.accounts.get_by_id_async(bank.account_id("2600000001"), includes=["user"])
        await unit_of_work.begin_transaction_async()
        await _write_to_several_tables(unit_of_work, bank, new_role)
        unit_of_work.transactions.add_single(_transaction(bank, "2600000001", "Deposit", "Credit"))  # refused

        with pytest.raises(IntegrityError, match="refused by test"):
            await unit_of_work.commit_transaction_async()

        await _assert_several_tables_untouched(persisted, bank)
        assert (account.Balance, account.user.FirstName) == (Decimal("100.00"), "Ada")

    async def test_staged_change_breaking_a_constraint_fails_the_commit_and_nothing_is_committed(
            self, unit_of_work, bank, persisted, new_role):
        await unit_of_work.begin_transaction_async()
        await _write_to_several_tables(unit_of_work, bank, new_role)
        unit_of_work.roles.add_single(make_role("Customer"))  # the name is taken

        with pytest.raises(IntegrityError):
            await unit_of_work.commit_transaction_async()

        await _assert_several_tables_untouched(persisted, bank)

    async def test_commit_that_does_not_reach_the_database_is_rolled_back(self, commit_fails_factory, bank, persisted,
                                                                          new_role):
        async with UnitOfWork(commit_fails_factory) as unit_of_work:
            account = await unit_of_work.accounts.get_by_id_async(bank.account_id("2600000001"), includes=["user"])
            await unit_of_work.begin_transaction_async()
            await _write_to_several_tables(unit_of_work, bank, new_role)
            unit_of_work.accounts.update_single(account, {"Balance": Decimal("1.00")})

            with pytest.raises(ConnectionError, match="while committing"):
                await unit_of_work.commit_transaction_async()

            assert commit_fails_factory.sessions[0].calls == ["commit", "rollback"]
            assert (account.Balance, account.user.FirstName) == (Decimal("100.00"), "Ada")
            with pytest.raises(RuntimeError, match="no transaction"):
                await unit_of_work.rollback_transaction_async()

        assert commit_fails_factory.sessions[0].calls == ["commit", "rollback", "close"]
        await _assert_several_tables_untouched(persisted, bank)

    async def test_failed_commit_ends_the_transaction_and_the_unit_of_work_stays_usable(self, unit_of_work, bank,
                                                                                       persisted, new_role):
        await unit_of_work.begin_transaction_async()
        unit_of_work.roles.add_single(make_role("Customer"))
        with pytest.raises(IntegrityError):
            await unit_of_work.commit_transaction_async()

        with pytest.raises(RuntimeError, match="no transaction"):
            await unit_of_work.rollback_transaction_async()
        await unit_of_work.begin_transaction_async()
        role = await unit_of_work.roles.add_single_async(new_role())
        await unit_of_work.commit_transaction_async()

        assert await persisted.count(Role, Role.Name == role.Name) == 1


def _transaction(bank, number, type_name, mode_name, amount="30.00", transfer_reference=None):
    account = bank.accounts[number]
    return Transaction(AccountId=account.id, UserId=bank.user_ids[account.owner],
                       TransactionTypeId=bank.transaction_type_ids[type_name],
                       TransactionModeId=bank.transaction_mode_ids[mode_name],
                       TransactionStatusId=bank.transaction_status_ids["Completed"], Amount=Decimal(amount),
                       TransferReference=transfer_reference)


# ---------------------------------------------------------------------------
# The unit of work ends with an unfinished transaction
# ---------------------------------------------------------------------------

class TestUnfinishedTransaction:
    async def test_block_ending_without_a_commit_rolls_the_transaction_back(self, recording_factory, engine, bank,
                                                                            persisted, new_role):
        async with UnitOfWork(recording_factory) as unit_of_work:
            await unit_of_work.begin_transaction_async()
            await _write_to_several_tables(unit_of_work, bank, new_role)

        assert recording_factory.sessions[0].calls == ["rollback", "close"]
        assert engine.pool.checkedout() == 0
        await _assert_several_tables_untouched(persisted, bank)

    async def test_block_that_raises_in_a_transaction_rolls_it_back_and_the_error_propagates(
            self, recording_factory, engine, bank, persisted, new_role):
        with pytest.raises(LookupError, match="stop"):
            async with UnitOfWork(recording_factory) as unit_of_work:
                await unit_of_work.begin_transaction_async()
                await _write_to_several_tables(unit_of_work, bank, new_role)
                raise LookupError("stop")

        assert recording_factory.sessions[0].calls == ["rollback", "close"]
        assert engine.pool.checkedout() == 0
        await _assert_several_tables_untouched(persisted, bank)

    async def test_block_ending_after_a_failure_in_the_transaction_commits_nothing(self, recording_factory, bank,
                                                                                  persisted, new_role):
        async with UnitOfWork(recording_factory) as unit_of_work:
            await unit_of_work.begin_transaction_async()
            await _write_to_several_tables(unit_of_work, bank, new_role)
            with pytest.raises(IntegrityError):
                await unit_of_work.roles.add_single_async(make_role("Customer"))
            await unit_of_work.roles.add_single_async(new_role())

        assert "commit" not in recording_factory.sessions[0].calls
        await _assert_several_tables_untouched(persisted, bank)

    async def test_entities_stay_readable_with_the_values_they_had_before_the_transaction(self, session_factory,
                                                                                        bank):
        async with UnitOfWork(session_factory) as unit_of_work:
            account = await unit_of_work.accounts.get_by_id_async(bank.account_id("2600000001"), includes=["user"])
            await unit_of_work.begin_transaction_async()
            unit_of_work.accounts.update_single(account, {"Balance": Decimal("1.00")})
            await unit_of_work.save_changes_async()
            await unit_of_work.users.update_single_async(account.user, {"FirstName": "Adaeze"})

        assert inspect(account).detached
        assert (account.Balance, account.user.FirstName) == (Decimal("100.00"), "Ada")

    async def test_transaction_ends_with_its_unit_of_work(self, session_factory, new_role):
        unit_of_work = UnitOfWork(session_factory)
        async with unit_of_work:
            await unit_of_work.begin_transaction_async()

        with pytest.raises(RuntimeError, match="not active"):
            await unit_of_work.commit_transaction_async()
        async with unit_of_work:  # entered again: a new session, without a transaction
            with pytest.raises(RuntimeError, match="no transaction"):
                await unit_of_work.commit_transaction_async()
            await unit_of_work.begin_transaction_async()
            await unit_of_work.roles.add_single_async(new_role())
            await unit_of_work.commit_transaction_async()

    @pytest.mark.parametrize("operation", [
        pytest.param(lambda unit_of_work: unit_of_work.begin_transaction_async(), id="begin_transaction_async"),
        pytest.param(lambda unit_of_work: unit_of_work.commit_transaction_async(), id="commit_transaction_async"),
        pytest.param(lambda unit_of_work: unit_of_work.rollback_transaction_async(), id="rollback_transaction_async"),
    ])
    async def test_unit_of_work_must_be_active(self, session_factory, operation):
        with pytest.raises(RuntimeError, match="not active"):
            await operation(UnitOfWork(session_factory))


# ---------------------------------------------------------------------------
# Atomic changes to two or more tables: added, updated or deleted together, or not at all
# ---------------------------------------------------------------------------

NEW_EMAIL = "eve@example.com"
NEW_ACCOUNT_NUMBER = "2700000001"


async def _add_customer(unit_of_work, bank):
    user = await unit_of_work.users.add_single_async(User(LastName="Okoro", FirstName="Eve", Email=NEW_EMAIL,
                                                          UserTypeId=bank.user_type_ids["Customer"], Password="hash"))
    unit_of_work.user_roles.add_single(UserRole(UserId=user.Id, RoleId=bank.role_ids["Customer"],
                                                UserTypeId=bank.user_type_ids["Customer"]))
    unit_of_work.customers.add_single(Customer(UserId=user.Id, Address="Eve Street"))
    await unit_of_work.save_changes_async()
    unit_of_work.accounts.add_single(Account(UserId=user.Id, AccountTypeId=bank.account_type_ids["Savings"],
                                             AccountNumber=NEW_ACCOUNT_NUMBER, Balance=Decimal("0.00")))


async def _customer_added(persisted, bank):
    users = await persisted.all(select(User).where(User.Email == NEW_EMAIL))
    assert len(users) == 1
    assert await persisted.count(UserRole, UserRole.UserId == users[0].Id,
                                 UserRole.RoleId == bank.role_ids["Customer"]) == 1
    assert await persisted.count(Customer, Customer.UserId == users[0].Id) == 1
    assert await persisted.count(Account, Account.AccountNumber == NEW_ACCOUNT_NUMBER,
                                 Account.UserId == users[0].Id) == 1


async def _no_customer_added(persisted, bank):
    assert await persisted.count(User, User.Email == NEW_EMAIL) == 0
    assert await persisted.count(User) == len(bank.user_ids)
    assert await persisted.count(UserRole) == len(bank.user_ids)
    assert await persisted.count(Customer) == 3
    assert await persisted.count(Account, Account.AccountNumber == NEW_ACCOUNT_NUMBER) == 0


async def _update_customer(unit_of_work, bank):
    account = await unit_of_work.accounts.get_by_id_async(bank.account_id("2600000001"), includes=["user"])
    unit_of_work.accounts.update_single(account, {"Balance": Decimal("150.00")})
    await unit_of_work.save_changes_async()
    await unit_of_work.users.update_single_async(account.user, {"FirstName": "Adaeze"})
    unit_of_work.customers.update_range(Customer.UserId == account.UserId, values={"Address": "New Street"})


async def _customer_updated(persisted, bank):
    assert await _balance(persisted, bank, "2600000001") == Decimal("150.00")
    assert (await persisted.get(User, bank.user_ids["Ada"])).FirstName == "Adaeze"
    assert await persisted.count(Customer, Customer.UserId == bank.user_ids["Ada"],
                                 Customer.Address == "New Street") == 1


async def _customer_not_updated(persisted, bank):
    assert await _balance(persisted, bank, "2600000001") == Decimal("100.00")
    assert (await persisted.get(User, bank.user_ids["Ada"])).FirstName == "Ada"
    assert await persisted.count(Customer, Customer.UserId == bank.user_ids["Ada"],
                                 Customer.Address == "Ada Street") == 1


async def _delete_customer(unit_of_work, bank):
    await unit_of_work.transactions.delete_by_id_async(bank.transaction_ids[1])  # Ben's deposit
    await unit_of_work.accounts.delete_by_id_async(bank.account_id("2600000004"))  # Cy's only account
    customer = await unit_of_work.customers.get_single_async(Customer.UserId == bank.user_ids["Cy"], includes=["user"])
    unit_of_work.customers.delete_single(customer)
    await unit_of_work.user_roles.delete_by_id_async(bank.user_role_ids["Cy"])
    await unit_of_work.save_changes_async()
    unit_of_work.users.delete_single(customer.user)


async def _customer_deleted(persisted, bank):
    assert await persisted.get(Transaction, bank.transaction_ids[1]) is None
    assert await persisted.get(Account, bank.account_id("2600000004")) is None
    assert await persisted.count(Customer, Customer.UserId == bank.user_ids["Cy"]) == 0
    assert await persisted.get(UserRole, bank.user_role_ids["Cy"]) is None
    assert await persisted.get(User, bank.user_ids["Cy"]) is None


async def _customer_not_deleted(persisted, bank):
    assert await persisted.get(Transaction, bank.transaction_ids[1]) is not None
    assert await persisted.get(Account, bank.account_id("2600000004")) is not None
    assert await persisted.count(Customer, Customer.UserId == bank.user_ids["Cy"]) == 1
    assert await persisted.get(UserRole, bank.user_role_ids["Cy"]) is not None
    assert await persisted.get(User, bank.user_ids["Cy"]) is not None


async def _transfer(unit_of_work, bank):
    accounts = await unit_of_work.accounts.get_range_async(
        Account.AccountNumber.in_(["2600000001", "2600000003"]), order_by=[Account.Id], for_update=True)
    by_number = {account.AccountNumber: account for account in accounts}
    sender, receiver = by_number["2600000001"], by_number["2600000003"]
    unit_of_work.accounts.update_single(sender, {"Balance": sender.Balance - Decimal("30.00")})
    unit_of_work.accounts.update_single(receiver, {"Balance": receiver.Balance + Decimal("30.00")})
    await unit_of_work.save_changes_async()
    unit_of_work.transactions.add_range([
        _transaction(bank, "2600000001", "Transfer", "Debit", transfer_reference=TRANSFER_REFERENCE),
        _transaction(bank, "2600000003", "Transfer", "Credit", transfer_reference=TRANSFER_REFERENCE),
    ])


async def _transferred(persisted, bank):
    assert await _balance(persisted, bank, "2600000001") == Decimal("70.00")
    assert await _balance(persisted, bank, "2600000003") == Decimal("230.00")
    assert await persisted.count(Transaction, Transaction.TransferReference == TRANSFER_REFERENCE) == 2


async def _not_transferred(persisted, bank):
    assert await _balance(persisted, bank, "2600000001") == Decimal("100.00")
    assert await _balance(persisted, bank, "2600000003") == Decimal("200.00")
    assert await persisted.count(Transaction, Transaction.TransferReference == TRANSFER_REFERENCE) == 0


@dataclass(frozen=True)
class MultiTableChange:
    """Changes to several tables made in one transaction. `make` writes them - partly with _async operations and
    save_changes_async(), and its last change is still staged, so it reaches the database at the commit;
    `refused_by` is a trigger that makes that last change fail; `applied` / `untouched` check what is committed."""

    make: Callable[..., Awaitable[None]]
    refused_by: str
    applied: Callable[..., Awaitable[None]]
    untouched: Callable[..., Awaitable[None]]


MULTI_TABLE_CHANGES = [
    pytest.param(MultiTableChange(_add_customer, "BEFORE INSERT ON Accounts", _customer_added, _no_customer_added),
                 id="add-user-role-customer-account"),
    pytest.param(MultiTableChange(_update_customer, "BEFORE UPDATE ON Customers", _customer_updated,
                                  _customer_not_updated),
                 id="update-account-user-customer"),
    pytest.param(MultiTableChange(_delete_customer, "BEFORE DELETE ON Users", _customer_deleted,
                                  _customer_not_deleted),
                 id="delete-transaction-account-customer-role-user"),
    pytest.param(MultiTableChange(_transfer, "BEFORE INSERT ON Transactions", _transferred, _not_transferred),
                 id="transfer-update-accounts-add-transactions"),
]


@pytest.mark.parametrize("change", MULTI_TABLE_CHANGES)
class TestAtomicityAcrossTables:
    async def test_committed_changes_are_all_persisted(self, unit_of_work, bank, persisted, change):
        await unit_of_work.begin_transaction_async()
        await change.make(unit_of_work, bank)

        await unit_of_work.commit_transaction_async()

        await change.applied(persisted, bank)

    async def test_rolled_back_changes_are_all_undone(self, unit_of_work, bank, persisted, change):
        await unit_of_work.begin_transaction_async()
        await change.make(unit_of_work, bank)

        await unit_of_work.rollback_transaction_async()

        await change.untouched(persisted, bank)

    async def test_nothing_is_persisted_when_the_database_refuses_the_last_change(self, unit_of_work, bank,
                                                                                 persisted, failing_trigger, change):
        await failing_trigger(change.refused_by)
        await unit_of_work.begin_transaction_async()
        await change.make(unit_of_work, bank)

        with pytest.raises(IntegrityError, match="refused by test"):
            await unit_of_work.commit_transaction_async()

        await change.untouched(persisted, bank)

    async def test_nothing_is_persisted_when_an_operation_in_the_transaction_fails(self, unit_of_work, bank,
                                                                                  persisted, change):
        await unit_of_work.begin_transaction_async()
        await change.make(unit_of_work, bank)
        with pytest.raises(IntegrityError):
            await unit_of_work.roles.add_single_async(make_role("Customer"))

        with pytest.raises(RuntimeError, match="rolled back inside"):
            await unit_of_work.commit_transaction_async()

        await change.untouched(persisted, bank)

    async def test_nothing_is_persisted_when_the_unit_of_work_ends_without_a_commit(self, session_factory, bank,
                                                                                   persisted, change):
        async with UnitOfWork(session_factory) as unit_of_work:
            await unit_of_work.begin_transaction_async()
            await change.make(unit_of_work, bank)

        await change.untouched(persisted, bank)

    async def test_committed_changes_survive_a_later_rolled_back_transaction(self, unit_of_work, bank, persisted,
                                                                            new_role, change):
        await unit_of_work.begin_transaction_async()
        await change.make(unit_of_work, bank)
        await unit_of_work.commit_transaction_async()

        await unit_of_work.begin_transaction_async()
        await unit_of_work.roles.add_single_async(new_role())
        await unit_of_work.rollback_transaction_async()

        await change.applied(persisted, bank)


# ---------------------------------------------------------------------------
# save_changes_async and save_async: commit at once without a transaction, as before
# ---------------------------------------------------------------------------

class TestSavingWithoutTransaction:
    async def test_save_changes_commits_at_once(self, recording_factory, bank, persisted, new_role):
        async with UnitOfWork(recording_factory) as unit_of_work:
            role = unit_of_work.roles.add_single(new_role())
            account = await unit_of_work.accounts.get_by_id_async(bank.account_id("2600000001"))
            unit_of_work.accounts.update_single(account, {"Balance": Decimal("1.00")})

            assert await unit_of_work.save_changes_async() == SaveChangesResult(added=1, updated=1)

            assert recording_factory.sessions[0].calls == ["commit"]
            assert await persisted.count(Role, Role.Name == role.Name) == 1
            assert await _balance(persisted, bank, "2600000001") == Decimal("1.00")

    async def test_save_async_commits_a_new_entity_at_once(self, recording_factory, engine, persisted, new_role):
        async with UnitOfWork(recording_factory) as unit_of_work:
            role = await unit_of_work.roles.save_async(new_role())

            assert recording_factory.sessions[0].calls == ["commit"]
            assert engine.pool.checkedout() == 0
            assert (await persisted.get(Role, role.Id)).Name == role.Name

    async def test_save_async_commits_an_existing_entity_at_once(self, recording_factory, bank, persisted):
        async with UnitOfWork(recording_factory) as unit_of_work:
            user = await unit_of_work.users.get_by_id_async(bank.user_ids["Ben"])
            user.FirstName = "Benedict"

            assert await unit_of_work.users.save_async(user) is user

            assert recording_factory.sessions[0].calls == ["commit"]
            assert (await persisted.get(User, user.Id)).FirstName == "Benedict"

    @pytest.mark.parametrize("end", ["commit_transaction_async", "rollback_transaction_async"])
    async def test_save_changes_and_save_async_commit_at_once_again_after_a_transaction(
            self, recording_factory, persisted, new_role, end):
        async with UnitOfWork(recording_factory) as unit_of_work:
            await unit_of_work.begin_transaction_async()
            await unit_of_work.roles.add_single_async(new_role())
            await getattr(unit_of_work, end)()
            session = recording_factory.sessions[0]
            calls = len(session.calls)

            staged = unit_of_work.roles.add_single(new_role())
            await unit_of_work.save_changes_async()
            assert session.calls[calls:] == ["commit"]
            assert await persisted.count(Role, Role.Name == staged.Name) == 1

            saved = await unit_of_work.roles.save_async(new_role())
            assert session.calls[calls:] == ["commit", "commit"]
            assert await persisted.count(Role, Role.Name == saved.Name) == 1

    @pytest.mark.parametrize("end, committed", [("commit_transaction_async", 1), ("rollback_transaction_async", 0)],
                             ids=["committed", "rolled-back"])
    async def test_inside_a_transaction_save_changes_and_save_async_leave_the_commit_to_the_transaction(
            self, recording_factory, bank, persisted, new_role, end, committed):
        async with UnitOfWork(recording_factory) as unit_of_work:
            await unit_of_work.begin_transaction_async()
            staged = unit_of_work.roles.add_single(new_role())
            await unit_of_work.save_changes_async()
            saved = await unit_of_work.roles.save_async(new_role())
            user = await unit_of_work.users.get_by_id_async(bank.user_ids["Ben"])
            user.FirstName = "Benedict"
            await unit_of_work.users.save_async(user)
            assert recording_factory.sessions[0].calls == []

            await getattr(unit_of_work, end)()

        for role in (staged, saved):
            assert await persisted.count(Role, Role.Name == role.Name) == committed
        assert (await persisted.get(User, bank.user_ids["Ben"])).FirstName == ("Benedict" if committed else "Ben")

    async def test_failed_save_without_a_transaction_rolls_back_only_that_save(self, recording_factory, persisted,
                                                                               new_role):
        async with UnitOfWork(recording_factory) as unit_of_work:
            committed = await unit_of_work.roles.add_single_async(new_role())
            unit_of_work.roles.add_single(make_role("Customer"))
            with pytest.raises(IntegrityError):
                await unit_of_work.save_changes_async()

        assert recording_factory.sessions[0].calls == ["commit", "rollback", "close"]
        assert await persisted.count(Role, Role.Name == committed.Name) == 1
