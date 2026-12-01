"""SQLAlchemy 2.x (AsyncSession) implementation of IUnitOfWork.

See Data/Interfaces/i_unit_of_work.py for how a unit of work is used.

Transactions: from begin_transaction_async() until the transaction is committed or rolled back, the unit of work and
its repositories get the session through a _TransactionSession - the same AsyncSession (the same connection and the
same database transaction), except that its commit() only writes (flushes) into the open transaction. The places that
commit on their own (save_changes_async() and the repositories' _async operations) therefore add their writes to the
one database transaction, unchanged; commit_transaction_async() commits the session once, at the end.
"""
from __future__ import annotations

from collections.abc import Iterator
from types import TracebackType
from typing import Any, TypeVar, cast

from sqlalchemy import event, inspect as sa_inspect
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Session, UOWTransaction, make_transient
from sqlalchemy.orm.attributes import set_committed_value

from Data.Implementations.repository import DEFAULT_BATCH_SIZE, LoadedState, Repository, RepositoryContext
from Data.Interfaces.i_repository import IRepository, TEntity
from Data.Interfaces.i_unit_of_work import IUnitOfWork, SaveChangesResult
from Data.database_orm_async import Database
from Models.Entities import (Account, AccountType, Customer, Role, RoleClaim, Staff, Transaction, TransactionMode,
                             TransactionStatus, TransactionType, User, UserClaim, UserRole, UserType)
from Models.Entities.base_entity import BaseEntity

TUnitOfWork = TypeVar("TUnitOfWork", bound="UnitOfWork")


class UnitOfWork(IUnitOfWork):
    """One AsyncSession, the repositories that work on it, and the changes staged through them."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession] | None = None, *,
                 batch_size: int = DEFAULT_BATCH_SIZE) -> None:
        """``session_factory`` defaults to the application's async session factory (Data/database_orm_async).
        ``batch_size`` is the number of rows bulk operations load, write or delete per round trip."""
        if batch_size < 1:
            raise ValueError("batch_size must be at least 1")
        self._session_factory = session_factory if session_factory is not None else Database().SessionLocal
        self._batch_size = batch_size
        self._context: _UnitOfWorkContext | None = None
        self._repositories: dict[type[BaseEntity], Repository[Any]] = {}

    # ------------------------------------------------------------------------------------------------------
    # Lifetime
    # ------------------------------------------------------------------------------------------------------

    async def __aenter__(self: TUnitOfWork) -> TUnitOfWork:
        if self._context is not None:
            raise RuntimeError("this unit of work is already active; use a new UnitOfWork for a nested operation")
        session = self._session_factory()
        # Staged changes reach the database only in save_changes_async(); queries must not flush them early.
        session.sync_session.autoflush = False
        # _async operations commit on this session; entities must stay loaded after those commits.
        session.sync_session.expire_on_commit = False
        self._context = _UnitOfWorkContext(session, self._batch_size)
        return self

    async def __aexit__(self, exc_type: type[BaseException] | None, exc: BaseException | None,
                        traceback: TracebackType | None) -> None:
        context, self._context = self._context, None
        self._repositories.clear()
        if context is None:
            return
        transaction, context.transaction = context.transaction, None
        session = context.close()  # repositories of this unit of work stop working; staged work is dropped
        if session is None:
            return
        try:
            if transaction is not None:
                # A transaction that was not committed is rolled back, whether the block raised or not.
                await _roll_back_transaction_async(transaction)
            elif exc_type is not None:
                loaded = LoadedState(session)
                await session.rollback()
                loaded.restore(session)
        finally:
            await _dispose_session_async(session)

    @property
    def is_active(self) -> bool:
        return self._context is not None

    # ------------------------------------------------------------------------------------------------------
    # Repositories
    # ------------------------------------------------------------------------------------------------------

    def get_repository(self, model: type[TEntity]) -> IRepository[TEntity]:
        context = self._active_context()
        repository = self._repositories.get(model)
        if repository is None:
            repository = Repository(model, context)
            self._repositories[model] = repository
        return cast(IRepository[TEntity], repository)

    @property
    def roles(self) -> IRepository[Role]:
        return self.get_repository(Role)

    @property
    def user_types(self) -> IRepository[UserType]:
        return self.get_repository(UserType)

    @property
    def users(self) -> IRepository[User]:
        return self.get_repository(User)

    @property
    def user_roles(self) -> IRepository[UserRole]:
        return self.get_repository(UserRole)

    @property
    def user_claims(self) -> IRepository[UserClaim]:
        return self.get_repository(UserClaim)

    @property
    def role_claims(self) -> IRepository[RoleClaim]:
        return self.get_repository(RoleClaim)

    @property
    def staff(self) -> IRepository[Staff]:
        return self.get_repository(Staff)

    @property
    def customers(self) -> IRepository[Customer]:
        return self.get_repository(Customer)

    @property
    def account_types(self) -> IRepository[AccountType]:
        return self.get_repository(AccountType)

    @property
    def accounts(self) -> IRepository[Account]:
        return self.get_repository(Account)

    @property
    def transaction_types(self) -> IRepository[TransactionType]:
        return self.get_repository(TransactionType)

    @property
    def transaction_modes(self) -> IRepository[TransactionMode]:
        return self.get_repository(TransactionMode)

    @property
    def transaction_statuses(self) -> IRepository[TransactionStatus]:
        return self.get_repository(TransactionStatus)

    @property
    def transactions(self) -> IRepository[Transaction]:
        return self.get_repository(Transaction)

    # ------------------------------------------------------------------------------------------------------
    # Persisting staged changes
    # ------------------------------------------------------------------------------------------------------

    async def save_changes_async(self) -> SaveChangesResult:
        context = self._active_context()
        session = context.session
        loaded = LoadedState(session)  # taken before anything is written, for a rollback
        counter = _FlushCounter(session)
        try:
            not_found = await context.pending_work.apply_async(session)
            await session.commit()
        except BaseException:
            context.pending_work.clear()
            await session.rollback()
            loaded.restore(session)
            raise
        finally:
            counter.close()
        return SaveChangesResult(added=counter.added, updated=counter.updated, deleted=counter.deleted,
                                 not_found=not_found)

    async def rollback_async(self) -> None:
        context = self._active_context()
        session = context.session
        loaded = LoadedState(session)
        context.pending_work.clear()
        await session.rollback()
        loaded.restore(session)

    # ------------------------------------------------------------------------------------------------------
    # Transactions
    # ------------------------------------------------------------------------------------------------------

    async def begin_transaction_async(self) -> None:
        context = self._active_context()
        if context.transaction is not None:
            raise RuntimeError("a transaction is already in progress in this unit of work; commit or roll it back "
                               "before beginning another (transactions are not nested)")
        session = context.session
        # The connection of the session's database transaction (the one earlier queries started, or a new one):
        # every operation until the commit or rollback runs on it.
        await session.connection()
        context.transaction = _TransactionSession(session)

    async def commit_transaction_async(self) -> None:
        context = self._active_context()
        transaction = _active_transaction(context)
        context.transaction = None  # the transaction ends here, committed or rolled back
        session = transaction.wrapped
        try:
            if transaction.rolled_back:
                raise RuntimeError("the transaction was rolled back inside (an operation in it failed, or "
                                   "rollback_async() was called); nothing was committed")
            await context.pending_work.apply_async(session)  # what is still staged
            await session.commit()
        except BaseException:
            context.pending_work.clear()
            await _roll_back_transaction_async(transaction)
            raise
        finally:
            transaction.close()

    async def rollback_transaction_async(self) -> None:
        context = self._active_context()
        transaction = _active_transaction(context)
        context.transaction = None
        context.pending_work.clear()
        await _roll_back_transaction_async(transaction)

    # ------------------------------------------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------------------------------------------

    def _active_context(self) -> _UnitOfWorkContext:
        if self._context is None:
            raise RuntimeError("the unit of work is not active; use it inside 'async with UnitOfWork() as ...'")
        return self._context


class _UnitOfWorkContext(RepositoryContext):
    """The state a unit of work shares with its repositories, and its transaction while one is in progress: then
    ``session`` - the session the unit of work and every repository work on - is the transaction's
    _TransactionSession, so their writes go into the transaction."""

    def __init__(self, session: AsyncSession, batch_size: int) -> None:
        super().__init__(session, batch_size)
        self.transaction: _TransactionSession | None = None

    @property
    def session(self) -> AsyncSession:
        session = super().session  # raises once the unit of work has ended
        return cast(AsyncSession, self.transaction) if self.transaction is not None else session

    def inserted_by_async_operation(self, entity: Any) -> None:
        if self.transaction is not None:
            self.transaction.original_values.record_inserted(entity)


class _TransactionSession:
    """The unit of work's session while a transaction is in progress.

    Every attribute and call goes to the wrapped AsyncSession - one session, one connection, one database
    transaction - except:

    * ``commit()`` only writes what is pending (flush) into the open transaction; the unit of work commits the
      wrapped session itself in commit_transaction_async();
    * ``rollback()`` rolls the whole database transaction back (a failed operation inside the transaction, or
      rollback_async()), and the transaction is marked as rolled back, so that it can no longer be committed.
    """

    def __init__(self, session: AsyncSession) -> None:
        self.wrapped = session
        self.rolled_back = False
        self.original_values = _OriginalValues(session)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.wrapped, name)

    def __contains__(self, entity: object) -> bool:
        return entity in self.wrapped

    def __iter__(self) -> Iterator[Any]:
        return iter(self.wrapped)

    async def commit(self) -> None:
        await self.wrapped.flush()

    async def rollback(self) -> None:
        self.rolled_back = True
        await self.wrapped.rollback()

    def close(self) -> None:
        self.original_values.close()


class _OriginalValues:
    """The values the entities had in the database before a transaction changed them, to put back when it is rolled
    back: the entities tracked when the transaction began (the values they were loaded with - columns and loaded
    relationships, staged changes left out), the entities loaded during the transaction (their columns as loaded)
    and the entities whose deletion is written during the transaction (the rollback brings them back). Also the
    entities whose rows _async operations insert during the transaction: the rollback removes those rows, so the
    entities are made new again."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session.sync_session
        self._values: dict[int, tuple[Any, dict[str, Any]]] = {}
        self._inserted: dict[int, Any] = {}
        for state in list(self._session.identity_map.all_states()):
            entity = state.obj()
            if entity is not None:
                self._values[id(entity)] = (entity, _loaded_values(state, with_relationships=True))
        # One bound method object per event, so they can be removed again.
        self._listeners = {"loaded_as_persistent": self._record_loaded, "persistent_to_deleted": self._record_deleted}
        for name, listener in self._listeners.items():
            event.listen(self._session, name, listener)

    def _record_loaded(self, session: Session, entity: Any) -> None:
        # Columns only: eagerly loaded collections may still be filling when an entity is reported as loaded.
        if id(entity) not in self._values:
            self._values[id(entity)] = (entity, _loaded_values(sa_inspect(entity), with_relationships=False))

    def _record_deleted(self, session: Session, entity: Any) -> None:
        # The rollback brings the entity back (without values); what was not recorded yet is recorded now.
        values = _loaded_values(sa_inspect(entity), with_relationships=True)
        _, recorded = self._values.setdefault(id(entity), (entity, {}))
        for key, value in values.items():
            recorded.setdefault(key, value)

    def record_inserted(self, entity: Any) -> None:
        """An _async operation inserted the entity's row (the entity represents it, tracked or not)."""
        self._inserted[id(entity)] = entity

    def restore(self) -> None:
        """After the rollback: put the values back on the entities the session still tracks, and make the entities
        whose rows _async operations inserted new again - not tracked, without an identity - as the session does
        with the objects it inserted itself."""
        for entity, values in self._values.values():
            if entity in self._session:
                for key, value in values.items():
                    set_committed_value(entity, key, value)
        for entity in self._inserted.values():
            if entity in self._session:
                self._session.expunge(entity)
            if sa_inspect(entity).key is not None:
                make_transient(entity)

    def close(self) -> None:
        for name, listener in self._listeners.items():
            if event.contains(self._session, name, listener):
                event.remove(self._session, name, listener)


def _loaded_values(state: Any, *, with_relationships: bool) -> dict[str, Any]:
    """The values an entity was loaded with (changes not yet written left out), by attribute name."""
    values: dict[str, Any] = {}
    for prop in state.mapper.column_attrs:
        if prop.key in state.dict:
            original = state.attrs[prop.key].history.non_added()
            values[prop.key] = original[0] if original else None
    if with_relationships:
        for relationship in state.mapper.relationships:
            if relationship.key in state.dict:
                original = state.attrs[relationship.key].history.non_added()
                if relationship.uselist:
                    values[relationship.key] = list(original)
                else:
                    values[relationship.key] = original[0] if original else None
    return values


def _active_transaction(context: _UnitOfWorkContext) -> _TransactionSession:
    if context.transaction is None:
        raise RuntimeError("no transaction is in progress; call begin_transaction_async() first")
    return context.transaction


async def _roll_back_transaction_async(transaction: _TransactionSession) -> None:
    """Roll the transaction's database transaction back. The entities stay readable: every entity tracked now keeps
    its loaded values, and then gets the values it had before the transaction changed it. Entities added in the
    transaction are no longer tracked, entities deleted in it are tracked again (the session does both when it
    rolls back)."""
    session = transaction.wrapped.sync_session
    # Everything tracked now, so it can still be read after the rollback (which expires every entity). Nothing is
    # dropped afterwards: the rollback itself decides which entities the session tracks.
    tracked = [(entity, _loaded_values(state, with_relationships=True))
               for state in list(session.identity_map.all_states()) if (entity := state.obj()) is not None]
    try:
        await transaction.wrapped.rollback()
    finally:
        for entity, values in tracked:
            if entity in session:
                for key, value in values.items():
                    set_committed_value(entity, key, value)
        transaction.original_values.restore()
        transaction.close()


class _FlushCounter:
    """Counts the rows each flush of a session inserts, updates and deletes, while it is listening."""

    def __init__(self, session: AsyncSession) -> None:
        self.added = 0
        self.updated = 0
        self.deleted = 0
        self._session = session.sync_session
        self._listener = self._after_flush  # one bound method object, so it can be removed again
        event.listen(self._session, "after_flush", self._listener)

    def _after_flush(self, session: Session, flush_context: UOWTransaction) -> None:
        # In after_flush the session still shows what this flush wrote as new / dirty / deleted.
        self.added += len(session.new)
        self.deleted += len(session.deleted)
        self.updated += sum(1 for entity in session.dirty if session.is_modified(entity, include_collections=False))

    def close(self) -> None:
        if event.contains(self._session, "after_flush", self._listener):
            event.remove(self._session, "after_flush", self._listener)


async def _dispose_session_async(session: AsyncSession) -> None:
    """Close the session, giving its connection back to the pool. If closing fails (e.g. a broken connection),
    the connection is invalidated instead of being returned to the pool."""
    try:
        await session.close()
    except BaseException:
        await session.invalidate()
        raise
