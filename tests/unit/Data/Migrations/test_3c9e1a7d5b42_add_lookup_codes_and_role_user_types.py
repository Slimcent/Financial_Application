"""The revision that adds the lookup codes, the roles' user types and Roles.Active
(Data/Migrations/versions/3c9e1a7d5b42_add_lookup_codes_and_role_user_types.py).

The schema is rendered offline as MySQL SQL (see migration_sql.py). The data the revision fills in - the code of every
existing lookup row and the user type of every existing role - is checked by running the revision's own data statements
on an in-memory SQLite database that holds the tables they read and write (SQLite accepts MySQL's quoted names and
CONCAT). The check that stops the upgrade runs against SQLite too.
"""
import sqlite3
import uuid

import pytest
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

from Data.Seed.lookup_seed import LOOKUP_SEEDS
from Models.Constants.app_constants import AppConstants
from Models.Entities import Role
from tests.unit.Data.Migrations.migration_sql import DATA_STATEMENT, apply_to_schema, column_clause

REVISION = "3c9e1a7d5b42"
PREVIOUS_REVISION = "faf8d4a5ab24"
NEXT_REVISION = "8d2f6b1c4e90"
LOOKUP_TABLES = ["UserTypes", "Roles", "AccountTypes", "TransactionTypes", "TransactionModes", "TransactionStatuses"]


@pytest.fixture(scope="module")
def upgrade_sql(revision_sql):
    return revision_sql(REVISION, "upgrade")


@pytest.fixture(scope="module")
def downgrade_sql(revision_sql):
    return revision_sql(REVISION, "downgrade")


@pytest.fixture(scope="module")
def schema_before(revision_sql, upgrade_path):
    """The schema of the previous revision."""
    schema = {}
    for revision in upgrade_path[:upgrade_path.index(REVISION)]:
        schema = apply_to_schema(revision_sql(revision, "upgrade"), schema)
    return schema


@pytest.fixture(scope="module")
def schema_after(schema_before, upgrade_sql):
    return apply_to_schema(upgrade_sql, schema_before)


@pytest.fixture(scope="module")
def revision_module(script):
    return script.get_revision(REVISION).module


def _position(statements, fragment):
    """The position of the one statement that contains `fragment`."""
    positions = [position for position, statement in enumerate(statements) if fragment in statement]
    assert len(positions) == 1, (fragment, positions)
    return positions[0]


def _data_statements(statements):
    return [statement for statement in statements if DATA_STATEMENT.match(statement)]


# ---------------------------------------------------------------------------
# Revision history and the values it was written with
# ---------------------------------------------------------------------------

def test_revision_follows_the_user_types_revision(script):
    assert script.get_revision(REVISION).down_revision == PREVIOUS_REVISION


def test_revision_is_followed_by_one_revision(script):
    assert [revision.revision for revision in script.walk_revisions() if revision.down_revision == REVISION] == \
           [NEXT_REVISION]


def test_codes_are_those_of_the_seed(revision_module):
    seeded = {seed.model.__tablename__: {row_id: row.code for row_id, row in seed.rows.items()} for seed in LOOKUP_SEEDS}

    assert {table: codes for table, (_, codes) in revision_module.LOOKUP_CODES.items()} == seeded


def test_role_user_types_are_those_of_the_seed(revision_module):
    roles = next(seed.rows for seed in LOOKUP_SEEDS if seed.model is Role)
    by_user_type = {user_type_id: tuple(sorted(role_id for role_id, row in roles.items()
                                               if row.values["UserTypeId"] == user_type_id))
                    for user_type_id in (AppConstants.CustomerUserTypeId, AppConstants.StaffUserTypeId)}

    assert (revision_module.CUSTOMER_USER_TYPE_ID, revision_module.STAFF_USER_TYPE_ID) == \
           (AppConstants.CustomerUserTypeId, AppConstants.StaffUserTypeId)
    assert by_user_type == {AppConstants.CustomerUserTypeId: revision_module.CUSTOMER_ROLE_IDS,
                            AppConstants.StaffUserTypeId: revision_module.STAFF_ROLE_IDS}


def test_code_length_is_that_of_the_entities(revision_module):
    assert revision_module.CODE_LENGTH == Role.__table__.c["Code"].type.length


# ---------------------------------------------------------------------------
# upgrade(): schema
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def entity_schema_then(entity_schema_at):
    """The schema of the entities at this revision (a later revision makes the database enforce the user type of a
    user's role)."""
    return entity_schema_at(REVISION)


@pytest.mark.parametrize("table_name", LOOKUP_TABLES)
def test_upgrade_changes_the_table_as_the_entity_defines_it(schema_before, schema_after, entity_schema_then,
                                                           table_name):
    assert schema_before[table_name] != entity_schema_then[table_name]
    assert schema_after[table_name] == entity_schema_then[table_name]


def test_upgrade_changes_no_other_table(schema_before, schema_after):
    for table_name in set(schema_before) - set(LOOKUP_TABLES):
        assert schema_after[table_name] == schema_before[table_name], table_name


@pytest.mark.parametrize("table_name", LOOKUP_TABLES)
def test_every_lookup_row_has_a_unique_code(schema_after, table_name):
    assert column_clause(schema_after, table_name, "Code") == "`Code` VARCHAR(50) NOT NULL"
    assert f"CONSTRAINT `uq_{table_name}_Code` UNIQUE (`Code`)" in schema_after[table_name]["definition"]


def test_every_role_belongs_to_exactly_one_user_type(schema_after):
    assert column_clause(schema_after, "Roles", "UserTypeId") == "`UserTypeId` INTEGER NOT NULL"
    assert "CONSTRAINT `fk_Roles_UserTypeId_UserTypes` FOREIGN KEY(`UserTypeId`) REFERENCES `UserTypes` (`Id`) " \
           "ON DELETE RESTRICT" in schema_after["Roles"]["definition"]


def test_existing_roles_stay_active(schema_after):
    # The column is added to a table that already holds roles: it needs a default, and that default is true.
    assert column_clause(schema_after, "Roles", "Active") == "`Active` BOOL NOT NULL DEFAULT true"


# ---------------------------------------------------------------------------
# upgrade(): order of the statements
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("table_name", LOOKUP_TABLES)
def test_codes_are_filled_in_before_they_are_required_and_unique(upgrade_sql, table_name):
    assert _position(upgrade_sql, f"ALTER TABLE `{table_name}` ADD COLUMN `Code` VARCHAR(50)") < \
           _position(upgrade_sql, f"UPDATE `{table_name}` SET `Code`") < \
           _position(upgrade_sql, f"ALTER TABLE `{table_name}` MODIFY `Code` VARCHAR(50) NOT NULL") < \
           _position(upgrade_sql, f"ADD CONSTRAINT `uq_{table_name}_Code`")


def test_roles_get_their_user_type_before_it_is_required_and_referenced(upgrade_sql):
    assert _position(upgrade_sql, "ALTER TABLE `Roles` ADD COLUMN `UserTypeId` INTEGER") < \
           _position(upgrade_sql, "UPDATE `Roles` SET `UserTypeId`") < \
           _position(upgrade_sql, "MODIFY `UserTypeId` INTEGER NOT NULL") < \
           _position(upgrade_sql, "CREATE INDEX `ix_Roles_UserTypeId`") < \
           _position(upgrade_sql, "ADD CONSTRAINT `fk_Roles_UserTypeId_UserTypes`")


def test_offline_sql_is_only_the_migration(upgrade_sql):
    # The check for users with a role of another user type queries the database: it is left out of offline SQL.
    assert upgrade_sql[0].startswith("ALTER TABLE `UserTypes` ADD COLUMN `Code`")
    assert not [statement for statement in upgrade_sql if statement.startswith("SELECT")]


# ---------------------------------------------------------------------------
# upgrade(): data
# ---------------------------------------------------------------------------

@pytest.fixture
def database():
    """An in-memory SQLite database with the tables the data statements read and write, as they are when the
    statements run: the lookup tables have their Code column, Roles its UserTypeId column, both still empty."""
    connection = sqlite3.connect(":memory:")
    connection.executescript("".join(
        f"CREATE TABLE `{table_name}` (`Id` INTEGER PRIMARY KEY, `Code` TEXT{', `UserTypeId` INTEGER' if table_name == 'Roles' else ''});"
        for table_name in LOOKUP_TABLES))
    connection.executescript("""
        CREATE TABLE `Users` (`Id` TEXT PRIMARY KEY, `UserTypeId` INTEGER NOT NULL);
        CREATE TABLE `UserRoles` (`Id` TEXT PRIMARY KEY, `UserId` TEXT NOT NULL UNIQUE, `RoleId` INTEGER NOT NULL);
    """)
    yield connection
    connection.close()


def _add_rows(database, table_name, *row_ids):
    database.executemany(f"INSERT INTO `{table_name}` (`Id`) VALUES (?)", [(row_id,) for row_id in row_ids])


def _add_user(database, user_type_id, role_id):
    user_id = uuid.uuid4().hex
    database.execute("INSERT INTO `Users` VALUES (?, ?)", (user_id, user_type_id))
    database.execute("INSERT INTO `UserRoles` VALUES (?, ?, ?)", (uuid.uuid4().hex, user_id, role_id))


def _run(database, statements):
    for statement in _data_statements(statements):
        database.execute(statement)


def test_seeded_rows_get_the_code_of_the_seed(database, upgrade_sql):
    for seed in LOOKUP_SEEDS:
        _add_rows(database, seed.model.__tablename__, *seed.rows)

    _run(database, upgrade_sql)

    for seed in LOOKUP_SEEDS:
        assert dict(database.execute(f"SELECT `Id`, `Code` FROM `{seed.model.__tablename__}`")) == \
               {row_id: row.code for row_id, row in seed.rows.items()}, seed.model.__tablename__


@pytest.mark.parametrize("table_name, expected_code", [
    ("UserTypes", "USER_TYPE_7"), ("Roles", "ROLE_7"), ("AccountTypes", "ACCOUNT_TYPE_7"),
    ("TransactionTypes", "TRANSACTION_TYPE_7"), ("TransactionModes", "TRANSACTION_MODE_7"),
    ("TransactionStatuses", "TRANSACTION_STATUS_7"),
])
def test_other_rows_get_a_code_made_of_the_table_and_their_identifier(database, upgrade_sql, table_name,
                                                                      expected_code):
    # e.g. an account type added through the account type service before codes existed
    _add_rows(database, table_name, 1, 7)

    _run(database, upgrade_sql)

    assert database.execute(f"SELECT `Code` FROM `{table_name}` WHERE `Id` = 7").fetchone() == (expected_code,)
    codes = [code for (code,) in database.execute(f"SELECT `Code` FROM `{table_name}`")]
    assert None not in codes and len(set(codes)) == len(codes)  # the column can be made required and unique


def test_roles_get_the_user_type_they_belong_to(database, upgrade_sql):
    _add_rows(database, "Roles", AppConstants.CustomerRoleId, AppConstants.StaffRoleId, AppConstants.AdminRoleId,
              AppConstants.SuperAdminRoleId, 7, 8)
    _add_user(database, AppConstants.StaffUserTypeId, 7)     # a role added later, held by staff members
    _add_user(database, AppConstants.StaffUserTypeId, 7)

    _run(database, upgrade_sql)

    assert dict(database.execute("SELECT `Id`, `UserTypeId` FROM `Roles`")) == {
        AppConstants.CustomerRoleId: AppConstants.CustomerUserTypeId,
        AppConstants.StaffRoleId: AppConstants.StaffUserTypeId,
        AppConstants.AdminRoleId: AppConstants.StaffUserTypeId,
        AppConstants.SuperAdminRoleId: AppConstants.StaffUserTypeId,
        7: AppConstants.StaffUserTypeId,        # the user type of the users who have it
        8: AppConstants.CustomerUserTypeId,     # nobody has it
    }


# ---------------------------------------------------------------------------
# upgrade(): users with a role of another user type stop it
# ---------------------------------------------------------------------------

@pytest.fixture
def users_database():
    """A database (SQLite) with users and their roles: a customer and a staff member, each with a role of their user
    type."""
    engine = create_engine("sqlite://")
    with engine.connect() as connection:
        connection.execute(text("CREATE TABLE `Users` (`Id` TEXT PRIMARY KEY, `UserTypeId` INTEGER NOT NULL)"))
        connection.execute(text("CREATE TABLE `UserRoles` (`UserId` TEXT NOT NULL UNIQUE, `RoleId` INTEGER NOT NULL)"))
        for user_id, user_type_id, role_id in (("customer", AppConstants.CustomerUserTypeId, AppConstants.CustomerRoleId),
                                               ("staff", AppConstants.StaffUserTypeId, AppConstants.AdminRoleId)):
            _add_user_row(connection, user_id, user_type_id, role_id)
        yield connection
    engine.dispose()


def _add_user_row(connection, user_id, user_type_id, role_id):
    connection.execute(text("INSERT INTO `Users` VALUES (:id, :user_type_id)"),
                       {"id": user_id, "user_type_id": user_type_id})
    connection.execute(text("INSERT INTO `UserRoles` VALUES (:id, :role_id)"), {"id": user_id, "role_id": role_id})


@pytest.mark.parametrize("user_type_id, role_id", [
    (AppConstants.CustomerUserTypeId, AppConstants.AdminRoleId),
    (AppConstants.StaffUserTypeId, AppConstants.CustomerRoleId),
], ids=["customer-with-admin-role", "staff-member-with-customer-role"])
def test_upgrade_stops_before_changing_anything_when_a_user_has_a_role_of_another_user_type(
        revision_module, users_database, user_type_id, role_id):
    _add_user_row(users_database, "odd-one", user_type_id, role_id)

    with Operations.context(MigrationContext.configure(connection=users_database)):
        with pytest.raises(RuntimeError, match=r"1 user\(s\) have a role that does not belong to their user type"):
            revision_module.upgrade()

    assert sorted(inspect(users_database).get_table_names()) == ["UserRoles", "Users"]  # nothing was changed


def test_upgrade_stops_when_users_of_both_user_types_share_a_role_added_later(revision_module, users_database):
    _add_user_row(users_database, "customer-7", AppConstants.CustomerUserTypeId, 7)
    _add_user_row(users_database, "staff-7", AppConstants.StaffUserTypeId, 7)

    with Operations.context(MigrationContext.configure(connection=users_database)):
        with pytest.raises(RuntimeError, match=r"1 user\(s\) have a role"):
            revision_module.upgrade()


def test_check_lets_the_upgrade_go_on_when_every_role_fits(revision_module, users_database):
    _add_user_row(users_database, "staff-7", AppConstants.StaffUserTypeId, 7)  # a role added later, staff only

    with Operations.context(MigrationContext.configure(connection=users_database)):
        assert revision_module._refuse_users_with_a_role_of_another_user_type() is None


# ---------------------------------------------------------------------------
# downgrade()
# ---------------------------------------------------------------------------

def test_downgrade_restores_the_schema_of_the_previous_revision(schema_before, schema_after, downgrade_sql):
    assert apply_to_schema(downgrade_sql, schema_after) == schema_before
    assert schema_after != schema_before


def test_downgrade_drops_the_foreign_key_before_the_index_it_uses(downgrade_sql):
    assert _position(downgrade_sql, "DROP FOREIGN KEY `fk_Roles_UserTypeId_UserTypes`") < \
           _position(downgrade_sql, "DROP INDEX `ix_Roles_UserTypeId`") < \
           _position(downgrade_sql, "ALTER TABLE `Roles` DROP COLUMN `UserTypeId`")


def test_downgrade_only_changes_the_lookup_tables(schema_after, downgrade_sql):
    downgraded = apply_to_schema(downgrade_sql, schema_after)

    for table_name in set(schema_after) - set(LOOKUP_TABLES):
        assert downgraded[table_name] == schema_after[table_name], table_name
    for table_name in LOOKUP_TABLES:
        assert downgraded[table_name] != schema_after[table_name], table_name
