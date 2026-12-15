"""Seed data for the lookup tables: UserTypes, Roles, AccountTypes, TransactionTypes, TransactionModes,
TransactionStatuses.

The services refer to these rows by the identifiers in Models/Constants/app_constants.py, so the rows are inserted
with exactly those identifiers. Every lookup row also has a Code: a stable identifier that is set when the row is
created and never changed. The seeding recognises its rows by their identifier and their code - not by their name,
which can be changed (renaming a seeded row is allowed and does not affect the seeding).

At start-up the application calls seed_lookups_on_first_run_async(): it checks that every lookup row the application
needs is there (one COUNT query per table) and writes only when rows are missing - on the first run against a new
database, and when a database misses some rows (e.g. a lookup value introduced later). Existing rows are never
changed.

Lookup data that contradicts the seed - a required identifier held by a row with another code, a required code held
by a row with another identifier, or the name of a missing row taken by another row - cannot be repaired
automatically: seeding stops with a LookupSeedError that lists the rows to correct.

To check and complete the lookup data without starting the application::

    python -m Data.Seed.lookup_seed
"""
from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import and_, or_
from sqlalchemy.exc import IntegrityError

from Data.Interfaces.i_unit_of_work import IUnitOfWork
from Infrastructure.Logging.logger import logger
from Models.Constants.app_constants import AppConstants
from Models.Entities import AccountType, Role, TransactionMode, TransactionStatus, TransactionType, UserType


@dataclass(frozen=True)
class SeedRow:
    """One lookup row: its code, its name and the other columns it is created with (e.g. a role's UserTypeId)."""

    code: str
    name: str
    values: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class LookupSeed:
    """The rows of one lookup table: {identifier: row}, and the attribute that holds the name."""

    model: type[Any]
    name_attribute: str
    rows: dict[int, SeedRow]


# In the order the rows are written: a role refers to its user type.
LOOKUP_SEEDS: tuple[LookupSeed, ...] = (
    LookupSeed(UserType, "Name", {
        AppConstants.CustomerUserTypeId: SeedRow("CUSTOMER", "Customer"),
        AppConstants.StaffUserTypeId: SeedRow("STAFF", "Staff"),
    }),
    LookupSeed(Role, "Name", {
        AppConstants.CustomerRoleId: SeedRow("CUSTOMER", "Customer", {"UserTypeId": AppConstants.CustomerUserTypeId}),
        AppConstants.StaffRoleId: SeedRow("STAFF", "Staff", {"UserTypeId": AppConstants.StaffUserTypeId}),
        AppConstants.AdminRoleId: SeedRow("ADMIN", "Admin", {"UserTypeId": AppConstants.StaffUserTypeId}),
        AppConstants.SuperAdminRoleId: SeedRow("SUPER_ADMIN", "SuperAdmin",
                                               {"UserTypeId": AppConstants.StaffUserTypeId}),
    }),
    LookupSeed(AccountType, "Type", {
        AppConstants.SavingsAccountTypeId: SeedRow("SAVINGS", "Savings"),
        AppConstants.CurrentAccountTypeId: SeedRow("CURRENT", "Current"),
    }),
    LookupSeed(TransactionType, "Name", {
        AppConstants.DepositTransactionTypeId: SeedRow("DEPOSIT", "Deposit"),
        AppConstants.TransferTransactionTypeId: SeedRow("TRANSFER", "Transfer"),
        AppConstants.WithdrawalTransactionTypeId: SeedRow("WITHDRAWAL", "Withdrawal"),
    }),
    LookupSeed(TransactionMode, "Name", {
        AppConstants.CreditTransactionModeId: SeedRow("CREDIT", "Credit"),
        AppConstants.DebitTransactionModeId: SeedRow("DEBIT", "Debit"),
    }),
    LookupSeed(TransactionStatus, "Name", {
        AppConstants.PendingTransactionStatusId: SeedRow("PENDING", "Pending"),
        AppConstants.CompletedTransactionStatusId: SeedRow("COMPLETED", "Completed"),
        AppConstants.FailedTransactionStatusId: SeedRow("FAILED", "Failed"),
    }),
)


class LookupSeedError(Exception):
    """The lookup data in the database contradicts the seed and has to be corrected by hand."""


def seeded_codes(model: type[Any]) -> frozenset[str]:
    """The codes of the rows the seed adds to the table of ``model``; empty for a table it does not seed.

    The application relies on these rows (the services refer to them through AppConstants), so the services refuse to
    delete them; they can be renamed.
    """
    return frozenset(row.code for seed in LOOKUP_SEEDS if seed.model is model for row in seed.rows.values())


def is_seeded(row: Any) -> bool:
    """Whether a lookup row is one of the seeded rows, recognised by its code."""
    return row.Code in seeded_codes(type(row))


def _seeded_rows_criterion(seed: LookupSeed) -> Any:
    """The rows of the table that are seeded rows: the right identifier with the right code."""
    model = seed.model
    return or_(*(and_(model.Id == row_id, model.Code == row.code) for row_id, row in seed.rows.items()))


async def missing_lookup_rows_async(unit_of_work: IUnitOfWork) -> dict[type[Any], dict[int, SeedRow]]:
    """The lookup rows the application needs that the database does not have - no row with the identifier and the
    code of the seed: {entity: {identifier: row}}.

    One COUNT query per table; the rows of a table are read only when some of them are missing.
    """
    missing: dict[type[Any], dict[int, SeedRow]] = {}
    for seed in LOOKUP_SEEDS:
        repository = unit_of_work.get_repository(seed.model)
        criterion = _seeded_rows_criterion(seed)
        if await repository.count_async(criterion) == len(seed.rows):
            continue
        present_ids = {row.Id for row in await repository.get_range_async(criterion)}
        missing[seed.model] = {row_id: row for row_id, row in seed.rows.items() if row_id not in present_ids}
    return missing


async def is_database_seeded_async(unit_of_work: IUnitOfWork) -> bool:
    """Whether every lookup row the application needs is in the database."""
    return not await missing_lookup_rows_async(unit_of_work)


async def seed_lookups_on_first_run_async(unit_of_work: IUnitOfWork) -> int:
    """Add the lookup rows the database misses - all of them on the first run - and return how many were added;
    0, without writing, when every row is there already.

    ``unit_of_work`` must be active. Raises LookupSeedError if the lookup data contradicts the seed. If another
    instance of the application seeds the same database at the same moment, this instance's save fails on the
    unique keys; that is accepted only if every row the application needs is there afterwards.
    """
    if await is_database_seeded_async(unit_of_work):
        return 0

    try:
        added = await seed_lookups_async(unit_of_work)
    except IntegrityError as error:
        if await is_database_seeded_async(unit_of_work):
            logger.info("Lookup data was seeded by another instance of the application.")
            return 0
        raise LookupSeedError("The lookup rows could not be added and are still missing: "
                              f"{_describe(await missing_lookup_rows_async(unit_of_work))}") from error

    logger.info(f"Seeded {added} missing lookup row(s).")
    return added


async def seed_lookups_async(unit_of_work: IUnitOfWork) -> int:
    """Add the lookup rows that are missing and save them, in one transaction; returns the number of rows added.

    ``unit_of_work`` must be active. Existing rows are never changed: a seeded row that was renamed keeps its name.
    Raises LookupSeedError, before writing anything, if a missing row cannot be added because another row holds its
    identifier (with another code), its code (with another identifier) or its name; the database then has to be
    corrected by hand.
    """
    missing = await missing_lookup_rows_async(unit_of_work)

    contradictions = []
    for seed in LOOKUP_SEEDS:
        rows = missing.get(seed.model, {})
        if rows:
            contradictions.extend(await _contradictions_async(unit_of_work, seed, rows))
    if contradictions:
        raise LookupSeedError("The lookup data contradicts the seed: " + "; ".join(contradictions))

    staged = 0
    for seed in LOOKUP_SEEDS:
        rows = missing.get(seed.model, {})
        if rows:
            unit_of_work.get_repository(seed.model).add_range(
                [seed.model(Id=row_id, Code=row.code, **{seed.name_attribute: row.name}, **row.values)
                 for row_id, row in rows.items()])
            staged += len(rows)

    if staged:
        await unit_of_work.save_changes_async()
    return staged


async def _contradictions_async(unit_of_work: IUnitOfWork, seed: LookupSeed, rows: dict[int, SeedRow]) -> list[str]:
    """Why the missing rows of a table cannot be added: the rows that hold their identifiers, codes or names."""
    model = seed.model
    name_column = getattr(model, seed.name_attribute)
    holders = await unit_of_work.get_repository(model).get_range_async(or_(
        model.Id.in_(list(rows)),
        model.Code.in_([row.code for row in rows.values()]),
        name_column.in_([row.name for row in rows.values()]),
    ), order_by=[model.Id])

    table = model.__tablename__
    contradictions = []
    for row_id, row in rows.items():
        for holder in holders:
            holder_name = getattr(holder, seed.name_attribute)
            if holder.Id == row_id:
                contradictions.append(f"{table} Id {row_id} has Code '{holder.Code}', the seed expects '{row.code}'")
            elif holder.Code == row.code:
                contradictions.append(f"{table} '{row.code}' has Id {holder.Id}, AppConstants expects Id {row_id}")
            elif holder_name == row.name:
                contradictions.append(f"{table} name '{row.name}' is used by Id {holder.Id}, so the row '{row.code}' "
                                      f"(Id {row_id}) cannot be added")
    return contradictions


def _describe(missing: dict[type[Any], dict[int, SeedRow]]) -> str:
    return "; ".join(f"{model.__tablename__} {row_id} '{row.code}'" for model, rows in missing.items()
                     for row_id, row in rows.items())


async def _main() -> None:
    from Data.Implementations.unit_of_work import UnitOfWork
    from Data.database_orm_async import Database

    database = Database()
    try:
        async with UnitOfWork(database.SessionLocal) as unit_of_work:
            added = await seed_lookups_async(unit_of_work)
        print(f"Lookup seeding finished: {added} row(s) added.")
    except LookupSeedError as error:
        print(f"Lookup seeding stopped: {error}")
    finally:
        await database.dispose()


if __name__ == "__main__":
    asyncio.run(_main())
