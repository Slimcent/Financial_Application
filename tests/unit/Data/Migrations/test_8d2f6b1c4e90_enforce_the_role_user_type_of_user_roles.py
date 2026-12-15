"""The revision that makes the database enforce the user type of a user's role
(Data/Migrations/versions/8d2f6b1c4e90_enforce_the_role_user_type_of_user_roles.py).

The schema is rendered offline as MySQL SQL (see migration_sql.py). The data the revision fills in - the user type of
every existing UserRoles row - is checked by running the revision's own data statement on an in-memory SQLite
database. The check that stops the upgrade runs against SQLite too.
"""
import sqlite3

import pytest
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

from Models.Constants.app_constants import AppConstants
from tests.unit.Data.Migrations.migration_sql import DATA_STATEMENT, apply_to_schema, column_clause

REVISION = "8d2f6b1c4e90"
PREVIOUS_REVISION = "3c9e1a7d5b42"
CHANGED_TABLES = ["UserRoles", "Roles"]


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
def entity_schema_then(entity_schema_at):
    return entity_schema_at(REVISION)


@pytest.fixture(scope="module")
def revision_module(script):
    return script.get_revision(REVISION).module


def _position(statements, fragment):
    """The position of the one statement that contains `fragment`."""
    positions = [position for position, statement in enumerate(statements) if fragment in statement]
    assert len(positions) == 1, (fragment, positions)
    return positions[0]


# ---------------------------------------------------------------------------
# Revision history
# ---------------------------------------------------------------------------

def test_revision_follows_the_lookup_codes_revision(script):
    assert script.get_revision(REVISION).down_revision == PREVIOUS_REVISION


def test_revision_is_the_head(script):
    assert script.get_heads() == [REVISION]


# ---------------------------------------------------------------------------
# upgrade(): schema
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("table_name", CHANGED_TABLES)
def test_upgrade_changes_the_table_as_the_entity_defines_it(schema_before, schema_after, entity_schema_then,
                                                           table_name):
    assert schema_before[table_name] != entity_schema_then[table_name]
    assert schema_after[table_name] == entity_schema_then[table_name]


def test_upgrade_changes_no_other_table(schema_before, schema_after):
    for table_name in set(schema_before) - set(CHANGED_TABLES):
        assert schema_after[table_name] == schema_before[table_name], table_name


def test_the_user_and_the_role_of_a_user_role_share_one_user_type(schema_after):
    definition = schema_after["UserRoles"]["definition"]

    assert column_clause(schema_after, "UserRoles", "UserTypeId") == "`UserTypeId` INTEGER NOT NULL"
    assert "CONSTRAINT `fk_UserRoles_UserId_UserTypeId_Users` FOREIGN KEY(`UserId`, `UserTypeId`) REFERENCES `Users` " \
           "(`Id`, `UserTypeId`) ON DELETE RESTRICT" in definition
    assert "CONSTRAINT `fk_UserRoles_RoleId_UserTypeId_Roles` FOREIGN KEY(`RoleId`, `UserTypeId`) REFERENCES `Roles` " \
           "(`Id`, `UserTypeId`) ON DELETE RESTRICT" in definition
    assert "CONSTRAINT `uq_Roles_Id_UserTypeId` UNIQUE (`Id`, `UserTypeId`)" in schema_after["Roles"]["definition"]


def test_role_index_is_replaced_by_the_role_and_user_type_index(schema_before, schema_after):
    def index_names(schema):
        return {index.split("`")[1] for index in schema["UserRoles"]["indexes"]}

    assert index_names(schema_before) == {"ix_UserRoles_RoleId"}
    assert index_names(schema_after) == {"ix_UserRoles_UserId_UserTypeId", "ix_UserRoles_RoleId_UserTypeId"}


# ---------------------------------------------------------------------------
# upgrade(): order of the statements
# ---------------------------------------------------------------------------

def test_user_type_is_filled_in_before_it_is_required_and_referenced(upgrade_sql):
    assert _position(upgrade_sql, "ALTER TABLE `UserRoles` ADD COLUMN `UserTypeId` INTEGER") < \
           _position(upgrade_sql, "UPDATE `UserRoles` SET `UserTypeId`") < \
           _position(upgrade_sql, "MODIFY `UserTypeId` INTEGER NOT NULL") < \
           _position(upgrade_sql, "ADD CONSTRAINT `fk_UserRoles_UserId_UserTypeId_Users`")


@pytest.mark.parametrize("foreign_key, keys", [
    ("fk_UserRoles_UserId_UserTypeId_Users", ["CREATE INDEX `ix_UserRoles_UserId_UserTypeId`"]),
    ("fk_UserRoles_RoleId_UserTypeId_Roles", ["CREATE INDEX `ix_UserRoles_RoleId_UserTypeId`",
                                              "ADD CONSTRAINT `uq_Roles_Id_UserTypeId`"]),
])
def test_composite_foreign_keys_are_added_once_their_keys_exist(upgrade_sql, foreign_key, keys):
    for key in keys:
        assert _position(upgrade_sql, key) < _position(upgrade_sql, f"ADD CONSTRAINT `{foreign_key}`")


def test_old_role_index_is_dropped_only_once_the_new_one_serves_the_foreign_key(upgrade_sql):
    # MySQL refuses to drop the only index a foreign key can use.
    assert _position(upgrade_sql, "CREATE INDEX `ix_UserRoles_RoleId_UserTypeId`") < \
           _position(upgrade_sql, "DROP INDEX `ix_UserRoles_RoleId` ON")


def test_offline_sql_is_only_the_migration(upgrade_sql):
    assert upgrade_sql[0].startswith("ALTER TABLE `UserRoles` ADD COLUMN `UserTypeId`")
    assert not [statement for statement in upgrade_sql if statement.startswith("SELECT")]


# ---------------------------------------------------------------------------
# upgrade(): data
# ---------------------------------------------------------------------------

def test_existing_user_roles_get_the_user_type_of_their_user(upgrade_sql):
    database = sqlite3.connect(":memory:")
    database.executescript("""
        CREATE TABLE `Users` (`Id` TEXT PRIMARY KEY, `UserTypeId` INTEGER NOT NULL);
        CREATE TABLE `UserRoles` (`Id` TEXT PRIMARY KEY, `UserId` TEXT NOT NULL, `RoleId` INTEGER NOT NULL,
                                  `UserTypeId` INTEGER);
    """)
    database.executemany("INSERT INTO `Users` VALUES (?, ?)", [("customer", AppConstants.CustomerUserTypeId),
                                                              ("staff", AppConstants.StaffUserTypeId)])
    database.executemany("INSERT INTO `UserRoles` (`Id`, `UserId`, `RoleId`) VALUES (?, ?, ?)",
                         [("1", "customer", AppConstants.CustomerRoleId), ("2", "staff", AppConstants.AdminRoleId)])

    for statement in upgrade_sql:
        if DATA_STATEMENT.match(statement):
            database.execute(statement)

    assert dict(database.execute("SELECT `UserId`, `UserTypeId` FROM `UserRoles`")) == {
        "customer": AppConstants.CustomerUserTypeId, "staff": AppConstants.StaffUserTypeId}


# ---------------------------------------------------------------------------
# upgrade(): users with a role of another user type stop it
# ---------------------------------------------------------------------------

@pytest.fixture
def roles_database():
    """A database (SQLite) with a customer and a staff member, each with a role of their user type."""
    engine = create_engine("sqlite://")
    with engine.connect() as connection:
        connection.execute(text("CREATE TABLE `Users` (`Id` TEXT PRIMARY KEY, `UserTypeId` INTEGER NOT NULL)"))
        connection.execute(text("CREATE TABLE `Roles` (`Id` INTEGER PRIMARY KEY, `UserTypeId` INTEGER NOT NULL)"))
        connection.execute(text("CREATE TABLE `UserRoles` (`UserId` TEXT NOT NULL UNIQUE, `RoleId` INTEGER NOT NULL)"))
        connection.execute(text("INSERT INTO `Roles` VALUES (:customer_role, :customer), (:admin_role, :staff)"),
                           {"customer_role": AppConstants.CustomerRoleId, "customer": AppConstants.CustomerUserTypeId,
                            "admin_role": AppConstants.AdminRoleId, "staff": AppConstants.StaffUserTypeId})
        for user_id, user_type_id, role_id in (("customer", AppConstants.CustomerUserTypeId, AppConstants.CustomerRoleId),
                                               ("staff", AppConstants.StaffUserTypeId, AppConstants.AdminRoleId)):
            connection.execute(text("INSERT INTO `Users` VALUES (:id, :user_type_id)"),
                               {"id": user_id, "user_type_id": user_type_id})
            connection.execute(text("INSERT INTO `UserRoles` VALUES (:id, :role_id)"), {"id": user_id, "role_id": role_id})
        yield connection
    engine.dispose()


def test_upgrade_stops_before_changing_anything_when_a_user_has_a_role_of_another_user_type(revision_module,
                                                                                          roles_database):
    roles_database.execute(text("UPDATE `UserRoles` SET `RoleId` = :admin WHERE `UserId` = 'customer'"),
                           {"admin": AppConstants.AdminRoleId})

    with Operations.context(MigrationContext.configure(connection=roles_database)):
        with pytest.raises(RuntimeError, match=r"1 user\(s\) have a role that does not belong to their user type"):
            revision_module.upgrade()

    assert [column["name"] for column in inspect(roles_database).get_columns("UserRoles")] == ["UserId", "RoleId"]


def test_check_lets_the_upgrade_go_on_when_every_role_fits(revision_module, roles_database):
    with Operations.context(MigrationContext.configure(connection=roles_database)):
        assert revision_module._refuse_users_with_a_role_of_another_user_type() is None


# ---------------------------------------------------------------------------
# downgrade()
# ---------------------------------------------------------------------------

def test_downgrade_restores_the_schema_of_the_previous_revision(schema_before, schema_after, downgrade_sql):
    assert apply_to_schema(downgrade_sql, schema_after) == schema_before
    assert schema_after != schema_before


def test_downgrade_gives_the_role_foreign_key_its_index_back_first(downgrade_sql):
    assert _position(downgrade_sql, "CREATE INDEX `ix_UserRoles_RoleId` ON") < \
           _position(downgrade_sql, "DROP INDEX `ix_UserRoles_RoleId_UserTypeId`")


def test_downgrade_drops_the_foreign_keys_before_the_keys_they_use(downgrade_sql):
    for foreign_key, key in (("fk_UserRoles_RoleId_UserTypeId_Roles", "DROP INDEX `uq_Roles_Id_UserTypeId`"),
                             ("fk_UserRoles_RoleId_UserTypeId_Roles", "DROP INDEX `ix_UserRoles_RoleId_UserTypeId`"),
                             ("fk_UserRoles_UserId_UserTypeId_Users", "DROP INDEX `ix_UserRoles_UserId_UserTypeId`")):
        assert _position(downgrade_sql, f"DROP FOREIGN KEY `{foreign_key}`") < _position(downgrade_sql, key)
