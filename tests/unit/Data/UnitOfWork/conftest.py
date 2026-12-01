"""Fixtures for the unit of work tests: sessions that record what the unit of work does with them, and a trigger
that makes the database refuse a write.

The database fixtures (engine, session_factory, bank, persisted, ...) come from tests/unit/Data/conftest.py.
"""
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


class RecordingSession(AsyncSession):
    """An AsyncSession that records the commit / rollback / close / invalidate calls made on it."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.calls = []

    async def commit(self):
        self.calls.append("commit")
        await super().commit()

    async def rollback(self):
        self.calls.append("rollback")
        await super().rollback()

    async def close(self):
        self.calls.append("close")
        await super().close()

    async def invalidate(self):
        self.calls.append("invalidate")
        await super().invalidate()


class ClosingFailsSession(RecordingSession):
    """A session whose connection breaks while it is being closed."""

    async def close(self):
        self.calls.append("close")
        raise ConnectionError("connection lost while closing")


class CommitFailsSession(RecordingSession):
    """A session whose connection breaks while it commits: nothing is committed."""

    async def commit(self):
        self.calls.append("commit")
        raise ConnectionError("connection lost while committing")


class RecordingSessionFactory:
    """A session factory (like async_sessionmaker) that keeps every session it creates."""

    def __init__(self, engine, session_class):
        self._factory = async_sessionmaker(bind=engine, class_=session_class, expire_on_commit=False)
        self.sessions = []

    def __call__(self, **kwargs):
        session = self._factory(**kwargs)
        self.sessions.append(session)
        return session


@pytest.fixture
def recording_factory(engine):
    return RecordingSessionFactory(engine, RecordingSession)


@pytest.fixture
def closing_fails_factory(engine):
    return RecordingSessionFactory(engine, ClosingFailsSession)


@pytest.fixture
def commit_fails_factory(engine):
    return RecordingSessionFactory(engine, CommitFailsSession)


@pytest.fixture
def failing_trigger(engine):
    """Install a trigger that makes the database refuse a statement (as a broken constraint would), e.g.
    ``await failing_trigger("BEFORE INSERT ON Accounts")``. Install it before the unit of work under test writes."""

    async def _install(timing_and_table):
        async with engine.begin() as connection:
            await connection.exec_driver_sql(
                f"CREATE TRIGGER refuse_in_test {timing_and_table} BEGIN SELECT RAISE(ABORT, 'refused by test'); END")

    return _install
