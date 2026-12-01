# 004 — Unit of Work Transactions

## Summary

Added transactions to the unit of work, for changes to two or more tables that must be saved together: `begin_transaction_async()`, `commit_transaction_async()` and `rollback_transaction_async()`. Between the begin and the commit or rollback, every repository operation runs on the unit of work's one session, in one database transaction, and nothing is committed before the commit. Outside a transaction, `save_changes_async()` and the repository `_async` operations work as before.

## Added

- `IUnitOfWork.begin_transaction_async()`, `commit_transaction_async()` and `rollback_transaction_async()` (`Data/Interfaces/i_unit_of_work.py`), implemented in `Data/Implementations/unit_of_work.py`.
- `RepositoryContext.inserted_by_async_operation()` (`Data/Implementations/repository.py`): the repository reports the entities whose rows an `_async` operation inserted.
- Test fixtures `CommitFailsSession`, `commit_fails_factory` and `failing_trigger` (`tests/unit/Data/UnitOfWork/conftest.py`).

## Usage

```python
async with UnitOfWork() as unit_of_work:
    await unit_of_work.begin_transaction_async()
    try:
        user = await unit_of_work.users.add_single_async(User(...))        # written, not committed
        unit_of_work.customers.add_single(Customer(UserId=user.Id, ...))  # staged
        await unit_of_work.commit_transaction_async()                      # both rows, one commit
    except Exception:
        await unit_of_work.rollback_transaction_async()                    # neither row
        raise
```

## Behaviour

| Situation | Result |
| --- | --- |
| `save_changes_async()` / `_async` write inside a transaction | Written into the transaction (flush), not committed; row locks are kept |
| `commit_transaction_async()` | Writes what is still staged, commits once, ends the transaction |
| `rollback_transaction_async()` | Undoes every write of the transaction, discards what is staged, ends the transaction |
| An operation inside the transaction fails (or `rollback_async()` is called) | The database rolls the whole transaction back; `commit_transaction_async()` then commits nothing, rolls back and raises `RuntimeError` |
| The commit fails | Everything is rolled back and the error is re-raised; the transaction has ended |
| The `async with` block ends without a commit | The transaction is rolled back |
| `begin_transaction_async()` during a transaction | `RuntimeError` (transactions are not nested) |
| `begin_transaction_async()` after reads or staged changes | The database transaction of the reads continues (row locks are kept); staged changes become part of the transaction |

- While a transaction is open, the unit of work and its repositories get the same `AsyncSession` through a private `_TransactionSession`, whose `commit()` only flushes. `save_changes_async()` and the repository's `_async` operations are unchanged.
- After a rollback, entities tracked when the transaction began get the values they had then; entities loaded during it, the values they were loaded with. Entities added in the transaction are no longer tracked; entities deleted in it are tracked again.
- No separate transaction manager, no nested transactions, no savepoints.

## Fixes Found by Testing

- An entity inserted by `add_single_async`, `add_range_async` or `save_async` inside a transaction still claimed to be a saved row after a rollback (the repository inserts a copy and marks the given entity as saved). The repository now reports such entities to the unit of work, which makes them new (transient) again when the transaction is rolled back.

## Testing

- Added `tests/unit/Data/UnitOfWork/test_unit_of_work_transactions.py` (98 tests, SQLite in memory, a fresh database per test): begin, commit, rollback, failures of repository operations inside a transaction, failed commits, a unit of work closed with an unfinished transaction, atomic changes to two or more tables (add, update, delete, transfer), and `save_changes_async()` / `save_async()` committing at once outside a transaction.
- Updated the unit of work contract test for the three new methods.
- Verified all 2,764 unit tests locally.

## Open Points

- SQLite locks a table that another connection has written to and not committed: tests read committed data only after the transaction has ended.
- Transactions have not been run against MySQL.
