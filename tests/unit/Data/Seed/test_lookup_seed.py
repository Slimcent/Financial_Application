"""Data/Seed/lookup_seed.py: the lookup rows the services refer to through AppConstants.

An empty database (schema only) stands for a first run; the `bank` test database (tests/unit/Data/conftest.py)
stands for a database that is already in use and misses two rows (the Withdrawal type and the Failed status).

The seeding recognises its rows by their identifier and their code; names can be changed.
"""
import pytest
import pytest_asyncio
from pydantic import TypeAdapter
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from unittest.mock import AsyncMock

from Data.Implementations.unit_of_work import UnitOfWork
from Data.Seed import lookup_seed
from Data.Seed.lookup_seed import (LOOKUP_SEEDS, LookupSeedError, is_database_seeded_async, is_seeded,
                                   missing_lookup_rows_async, seed_lookups_async, seed_lookups_on_first_run_async,
                                   seeded_codes)
from Models.Constants.app_constants import AppConstants
from Models.Dtos.Request.base_request import Code
from Models.Entities import AccountType, Base, Role, TransactionMode, TransactionStatus, TransactionType, UserType

pytestmark = [pytest.mark.filterwarnings("error::sqlalchemy.exc.SAWarning")]

# {entity: {identifier: (code, name)}}
EXPECTED_ROWS = {
    UserType: {AppConstants.CustomerUserTypeId: ("CUSTOMER", "Customer"),
               AppConstants.StaffUserTypeId: ("STAFF", "Staff")},
    Role: {AppConstants.CustomerRoleId: ("CUSTOMER", "Customer"), AppConstants.StaffRoleId: ("STAFF", "Staff"),
           AppConstants.AdminRoleId: ("ADMIN", "Admin"), AppConstants.SuperAdminRoleId: ("SUPER_ADMIN", "SuperAdmin")},
    AccountType: {AppConstants.SavingsAccountTypeId: ("SAVINGS", "Savings"),
                  AppConstants.CurrentAccountTypeId: ("CURRENT", "Current")},
    TransactionType: {AppConstants.DepositTransactionTypeId: ("DEPOSIT", "Deposit"),
                      AppConstants.TransferTransactionTypeId: ("TRANSFER", "Transfer"),
                      AppConstants.WithdrawalTransactionTypeId: ("WITHDRAWAL", "Withdrawal")},
    TransactionMode: {AppConstants.CreditTransactionModeId: ("CREDIT", "Credit"),
                      AppConstants.DebitTransactionModeId: ("DEBIT", "Debit")},
    TransactionStatus: {AppConstants.PendingTransactionStatusId: ("PENDING", "Pending"),
                        AppConstants.CompletedTransactionStatusId: ("COMPLETED", "Completed"),
                        AppConstants.FailedTransactionStatusId: ("FAILED", "Failed")},
}
ROW_COUNT = sum(len(rows) for rows in EXPECTED_ROWS.values())

# The user type of every seeded role: the customer role belongs to the customer user type, the others to the staff
# user type.
EXPECTED_ROLE_USER_TYPES = {AppConstants.CustomerRoleId: AppConstants.CustomerUserTypeId,
                            AppConstants.StaffRoleId: AppConstants.StaffUserTypeId,
                            AppConstants.AdminRoleId: AppConstants.StaffUserTypeId,
                            AppConstants.SuperAdminRoleId: AppConstants.StaffUserTypeId}

# The rows the `bank` test database does not have.
BANK_MISSING_ROWS = {TransactionType: {AppConstants.WithdrawalTransactionTypeId: ("WITHDRAWAL", "Withdrawal")},
                     TransactionStatus: {AppConstants.FailedTransactionStatusId: ("FAILED", "Failed")}}

# Which lookup table each AppConstants identifier belongs to (by the end of the constant's name).
CONSTANT_SUFFIXES = {"RoleId": Role, "UserTypeId": UserType, "AccountTypeId": AccountType,
                     "TransactionTypeId": TransactionType, "TransactionModeId": TransactionMode,
                     "TransactionStatusId": TransactionStatus}


@pytest_asyncio.fixture
async def empty_session_factory():
    """A new database with the schema and no rows: the application runs for the first time."""
    engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    yield async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    await engine.dispose()


async def _rows(session_factory):
    """{entity: {identifier: (code, name)}} of every lookup table."""
    async with session_factory() as session:
        rows = {}
        for seed in LOOKUP_SEEDS:
            entities = (await session.scalars(select(seed.model))).all()
            rows[seed.model] = {entity.Id: (entity.Code, getattr(entity, seed.name_attribute)) for entity in entities}
        return rows


def _as_codes_and_names(missing):
    return {model: {row_id: (row.code, row.name) for row_id, row in rows.items()} for model, rows in missing.items()}


async def _commit(session_factory, *entities):
    async with session_factory() as session:
        session.add_all(entities)
        await session.commit()


# ---------------------------------------------------------------------------
# The seed data
# ---------------------------------------------------------------------------

def test_seed_rows_use_the_identifiers_of_app_constants():
    assert {seed.model: {row_id: (row.code, row.name) for row_id, row in seed.rows.items()}
            for seed in LOOKUP_SEEDS} == EXPECTED_ROWS


@pytest.mark.parametrize("seed", LOOKUP_SEEDS, ids=lambda seed: seed.model.__name__)
def test_codes_and_names_are_unique_per_table(seed):
    assert len({row.code for row in seed.rows.values()}) == len(seed.rows)
    assert len({row.name for row in seed.rows.values()}) == len(seed.rows)


@pytest.mark.parametrize("seed", LOOKUP_SEEDS, ids=lambda seed: seed.model.__name__)
def test_codes_follow_the_rules_of_the_requests(seed):
    # A code a request would normalise differently (or refuse) could never be given to a row the same way.
    adapter = TypeAdapter(Code)

    for row in seed.rows.values():
        assert adapter.validate_python(row.code) == row.code


@pytest.mark.parametrize("constant", [name for name in vars(AppConstants) if name.endswith("Id")])
def test_every_lookup_identifier_constant_is_seeded(constant):
    model = next(model for suffix, model in CONSTANT_SUFFIXES.items() if constant.endswith(suffix))
    seeded = next(seed for seed in LOOKUP_SEEDS if seed.model is model)

    assert getattr(AppConstants, constant) in seeded.rows


def test_every_seeded_role_belongs_to_a_seeded_user_type():
    seeded = {seed.model: seed.rows for seed in LOOKUP_SEEDS}

    assert {role_id: row.values["UserTypeId"] for role_id, row in seeded[Role].items()} == EXPECTED_ROLE_USER_TYPES
    assert set(EXPECTED_ROLE_USER_TYPES.values()) <= set(seeded[UserType])


def test_user_types_are_seeded_before_the_roles_that_refer_to_them():
    order = [seed.model for seed in LOOKUP_SEEDS]

    assert order.index(UserType) < order.index(Role)


@pytest.mark.parametrize("model", list(EXPECTED_ROWS), ids=lambda model: model.__name__)
def test_seeded_codes_are_the_codes_of_the_seed(model):
    assert seeded_codes(model) == {code for code, _ in EXPECTED_ROWS[model].values()}


def test_tables_the_seed_does_not_fill_have_no_seeded_codes():
    from Models.Entities import User

    assert seeded_codes(User) == frozenset()


@pytest.mark.parametrize("row, expected", [
    (Role(Code="ADMIN", Name="Administrator"), True),          # recognised by the code, whatever its name
    (Role(Code="AUDITOR", Name="Admin"), False),               # a name alone does not make a row a seeded row
    (AccountType(Code="SAVINGS", Type="Savings Plus"), True),
    (AccountType(Code="RETIREMENT", Type="Retirement"), False),
    (UserType(Code="STAFF", Name="Staff"), True),
], ids=["renamed-role", "role-with-a-seeded-name", "renamed-account-type", "other-account-type", "user-type"])
def test_seeded_rows_are_recognised_by_their_code(row, expected):
    assert is_seeded(row) is expected


def test_no_two_constants_of_a_table_share_an_identifier():
    for suffix in CONSTANT_SUFFIXES:
        values = [value for name, value in vars(AppConstants).items() if name.endswith(suffix)]
        assert len(values) == len(set(values)), suffix


# ---------------------------------------------------------------------------
# First run
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestFirstRun:
    async def test_new_database_is_not_seeded(self, empty_session_factory):
        async with UnitOfWork(empty_session_factory) as unit_of_work:
            assert await is_database_seeded_async(unit_of_work) is False
            assert _as_codes_and_names(await missing_lookup_rows_async(unit_of_work)) == EXPECTED_ROWS

    async def test_missing_rows_of_a_database_in_use(self, session_factory, bank):
        async with UnitOfWork(session_factory) as unit_of_work:
            assert _as_codes_and_names(await missing_lookup_rows_async(unit_of_work)) == BANK_MISSING_ROWS

    async def test_first_run_seeds_every_lookup_row(self, empty_session_factory):
        async with UnitOfWork(empty_session_factory) as unit_of_work:
            added = await seed_lookups_on_first_run_async(unit_of_work)

        assert added == ROW_COUNT
        assert await _rows(empty_session_factory) == EXPECTED_ROWS

    async def test_seeded_roles_get_their_user_types_and_are_active(self, empty_session_factory):
        async with UnitOfWork(empty_session_factory) as unit_of_work:
            await seed_lookups_on_first_run_async(unit_of_work)

        async with empty_session_factory() as session:
            roles = (await session.scalars(select(Role))).all()

        assert {role.Id: role.UserTypeId for role in roles} == EXPECTED_ROLE_USER_TYPES
        assert {role.Active for role in roles} == {True}

    async def test_later_runs_only_check_and_never_write(self, empty_session_factory, monkeypatch):
        async with UnitOfWork(empty_session_factory) as unit_of_work:
            await seed_lookups_on_first_run_async(unit_of_work)

        async with UnitOfWork(empty_session_factory) as unit_of_work:
            save = AsyncMock(wraps=unit_of_work.save_changes_async)
            monkeypatch.setattr(unit_of_work, "save_changes_async", save)
            assert await is_database_seeded_async(unit_of_work) is True
            assert await seed_lookups_on_first_run_async(unit_of_work) == 0

        save.assert_not_awaited()
        assert await _rows(empty_session_factory) == EXPECTED_ROWS

    async def test_renamed_seeded_rows_are_still_recognised_by_their_code(self, empty_session_factory, monkeypatch,
                                                                         caplog):
        # Renaming a seeded row (e.g. through a future role service) is allowed: the seed does not care about names.
        async with UnitOfWork(empty_session_factory) as unit_of_work:
            await seed_lookups_on_first_run_async(unit_of_work)
        async with empty_session_factory() as session:
            await session.execute(update(Role).where(Role.Id == AppConstants.AdminRoleId).values(Name="Administrator"))
            await session.execute(update(AccountType).where(AccountType.Id == AppConstants.SavingsAccountTypeId)
                                  .values(Type="Savings Plus"))
            await session.commit()

        async with UnitOfWork(empty_session_factory) as unit_of_work:
            save = AsyncMock(wraps=unit_of_work.save_changes_async)
            monkeypatch.setattr(unit_of_work, "save_changes_async", save)
            assert await is_database_seeded_async(unit_of_work) is True
            assert await seed_lookups_on_first_run_async(unit_of_work) == 0

        save.assert_not_awaited()
        rows = await _rows(empty_session_factory)
        assert rows[Role][AppConstants.AdminRoleId] == ("ADMIN", "Administrator")
        assert rows[AccountType][AppConstants.SavingsAccountTypeId] == ("SAVINGS", "Savings Plus")
        assert "named" not in caplog.text  # no warning about the new names

    async def test_partly_seeded_database_is_completed_at_start_up(self, session_factory, bank):
        before = await _rows(session_factory)

        async with UnitOfWork(session_factory) as unit_of_work:
            assert await is_database_seeded_async(unit_of_work) is False
            assert await seed_lookups_on_first_run_async(unit_of_work) == 2

        after = await _rows(session_factory)
        assert {model: {row_id: after[model][row_id] for row_id in rows}
                for model, rows in BANK_MISSING_ROWS.items()} == BANK_MISSING_ROWS
        for model, rows in before.items():  # existing rows (e.g. the Retirement account type) are kept
            assert rows.items() <= after[model].items()

    async def test_completed_database_is_not_written_again(self, session_factory, bank, monkeypatch):
        async with UnitOfWork(session_factory) as unit_of_work:
            await seed_lookups_on_first_run_async(unit_of_work)
        before = await _rows(session_factory)

        async with UnitOfWork(session_factory) as unit_of_work:
            save = AsyncMock(wraps=unit_of_work.save_changes_async)
            monkeypatch.setattr(unit_of_work, "save_changes_async", save)
            assert await seed_lookups_on_first_run_async(unit_of_work) == 0

        save.assert_not_awaited()
        assert await _rows(session_factory) == before

    async def test_rows_seeded_by_another_instance_meanwhile_are_accepted(self, empty_session_factory, monkeypatch):
        # Both instances found rows missing; the other one saved first, so this save hits the unique keys.
        async def other_instance_seeds_first(unit_of_work):
            async with UnitOfWork(empty_session_factory) as other:
                await seed_lookups_async(other)
            raise IntegrityError("INSERT ...", {}, Exception("UNIQUE constraint failed: Roles.Code"))

        monkeypatch.setattr(lookup_seed, "seed_lookups_async", other_instance_seeds_first)

        async with UnitOfWork(empty_session_factory) as unit_of_work:
            assert await seed_lookups_on_first_run_async(unit_of_work) == 0

        assert await _rows(empty_session_factory) == EXPECTED_ROWS

    async def test_failed_save_with_rows_still_missing_is_an_error(self, empty_session_factory, monkeypatch):
        monkeypatch.setattr(lookup_seed, "seed_lookups_async",
                            AsyncMock(side_effect=IntegrityError("INSERT ...", {}, Exception("refused"))))

        async with UnitOfWork(empty_session_factory) as unit_of_work:
            with pytest.raises(LookupSeedError, match="still missing: UserTypes 1 'CUSTOMER'") as exc_info:
                await seed_lookups_on_first_run_async(unit_of_work)

        assert isinstance(exc_info.value.__cause__, IntegrityError)

    async def test_contradicting_lookup_data_stops_the_start_up(self, empty_session_factory):
        # The customer role's code exists with another identifier: the rows of AppConstants cannot be added.
        await _commit(empty_session_factory, Role(Id=5, Code="CUSTOMER", Name="Client",
                                                  UserTypeId=AppConstants.CustomerUserTypeId))

        async with UnitOfWork(empty_session_factory) as unit_of_work:
            with pytest.raises(LookupSeedError, match="Roles 'CUSTOMER' has Id 5, AppConstants expects Id 1"):
                await seed_lookups_on_first_run_async(unit_of_work)

        assert await _rows(empty_session_factory) == {**{model: {} for model in EXPECTED_ROWS},
                                                      Role: {5: ("CUSTOMER", "Client")}}


# ---------------------------------------------------------------------------
# Explicit seeding (python -m Data.Seed.lookup_seed)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
class TestExplicitSeeding:
    async def test_adds_only_the_missing_rows(self, session_factory, bank):
        # The bank database has no Withdrawal type and no Failed status.
        before = await _rows(session_factory)

        async with UnitOfWork(session_factory) as unit_of_work:
            added = await seed_lookups_async(unit_of_work)

        after = await _rows(session_factory)
        assert added == 2
        assert after[TransactionType] == {**before[TransactionType], AppConstants.WithdrawalTransactionTypeId:
                                          ("WITHDRAWAL", "Withdrawal")}
        assert after[TransactionStatus] == {**before[TransactionStatus], AppConstants.FailedTransactionStatusId:
                                            ("FAILED", "Failed")}
        assert {model: rows for model, rows in after.items() if model not in (TransactionType, TransactionStatus)} == \
            {model: rows for model, rows in before.items() if model not in (TransactionType, TransactionStatus)}

    async def test_nothing_missing_means_nothing_saved(self, empty_session_factory, monkeypatch):
        async with UnitOfWork(empty_session_factory) as unit_of_work:
            await seed_lookups_async(unit_of_work)

        async with UnitOfWork(empty_session_factory) as unit_of_work:
            save = AsyncMock(wraps=unit_of_work.save_changes_async)
            monkeypatch.setattr(unit_of_work, "save_changes_async", save)
            assert await seed_lookups_async(unit_of_work) == 0

        save.assert_not_awaited()

    async def test_existing_rows_are_never_changed(self, empty_session_factory, caplog):
        # The customer role is there under another name: it is kept, and only the missing rows are added.
        await _commit(empty_session_factory, Role(Id=AppConstants.CustomerRoleId, Code="CUSTOMER", Name="Client",
                                                  UserTypeId=AppConstants.CustomerUserTypeId))

        async with UnitOfWork(empty_session_factory) as unit_of_work:
            added = await seed_lookups_async(unit_of_work)

        assert added == ROW_COUNT - 1
        assert (await _rows(empty_session_factory))[Role] == {**EXPECTED_ROWS[Role],
                                                              AppConstants.CustomerRoleId: ("CUSTOMER", "Client")}
        assert "named" not in caplog.text

    async def test_contradicting_lookup_data_is_reported_before_writing(self, empty_session_factory):
        await _commit(empty_session_factory,
                      Role(Id=7, Code="STAFF", Name="Teller", UserTypeId=AppConstants.StaffUserTypeId),
                      TransactionMode(Id=9, Code="CREDIT", Name="Incoming"))

        async with UnitOfWork(empty_session_factory) as unit_of_work:
            with pytest.raises(LookupSeedError) as exc_info:
                await seed_lookups_async(unit_of_work)

        assert "Roles 'STAFF' has Id 7, AppConstants expects Id 2" in str(exc_info.value)
        assert "TransactionModes 'CREDIT' has Id 9, AppConstants expects Id 1" in str(exc_info.value)
        rows = await _rows(empty_session_factory)
        assert (rows[Role], rows[TransactionMode], rows[AccountType]) == \
            ({7: ("STAFF", "Teller")}, {9: ("CREDIT", "Incoming")}, {})

    async def test_identifier_held_by_a_row_with_another_code_is_reported(self, empty_session_factory):
        # Id 1 of Roles is someone else's role: the customer role cannot get its identifier.
        await _commit(empty_session_factory, Role(Id=AppConstants.CustomerRoleId, Code="CLIENT", Name="Client",
                                                  UserTypeId=AppConstants.CustomerUserTypeId))

        async with UnitOfWork(empty_session_factory) as unit_of_work:
            assert await is_database_seeded_async(unit_of_work) is False
            with pytest.raises(LookupSeedError, match="Roles Id 1 has Code 'CLIENT', the seed expects 'CUSTOMER'"):
                await seed_lookups_async(unit_of_work)

        assert (await _rows(empty_session_factory))[UserType] == {}  # nothing written

    async def test_name_of_a_missing_row_taken_by_another_row_is_reported(self, empty_session_factory):
        # Names are unique: a row named "Admin" with another code and identifier keeps the admin role from being added.
        await _commit(empty_session_factory, Role(Id=9, Code="SITE_ADMIN", Name="Admin",
                                                  UserTypeId=AppConstants.StaffUserTypeId))

        async with UnitOfWork(empty_session_factory) as unit_of_work:
            with pytest.raises(LookupSeedError,
                               match="Roles name 'Admin' is used by Id 9, so the row 'ADMIN' \\(Id 3\\) cannot be added"):
                await seed_lookups_async(unit_of_work)

        assert (await _rows(empty_session_factory))[Role] == {9: ("SITE_ADMIN", "Admin")}
