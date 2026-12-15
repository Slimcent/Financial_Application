"""The revision that adds user types, user roles and claims
(Data/Migrations/versions/faf8d4a5ab24_add_user_types_roles_and_claims.py).

The schema is rendered offline as MySQL SQL (see migration_sql.py). The data the revision moves - the user type of every
existing user, the role copied from Users.RoleId to UserRoles, and back on downgrade - is checked by running the
revision's own data statements on an in-memory SQLite database that holds the tables they read and write (SQLite
accepts MySQL's quoted names; MySQL's UUID() is provided). The check that stops the upgrade runs against SQLite too.
"""
import re
import sqlite3
import uuid

import pytest
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

from Data.Seed.lookup_seed import LOOKUP_SEEDS
from Models.Constants.app_constants import AppConstants
from Models.Entities import UserType
from tests.unit.Data.Migrations.migration_sql import DATA_STATEMENT, apply_to_schema, column_clause

REVISION = "faf8d4a5ab24"
PREVIOUS_REVISION = "87878a138824"
NEXT_REVISION = "3c9e1a7d5b42"
INITIAL_REVISION = "79366144bc84"
NEW_TABLES = ["UserTypes", "UserRoles", "UserClaims", "RoleClaims"]
CHANGED_TABLES = ["Users", "Staff", "Customers"]


@pytest.fixture(scope="module")
def upgrade_sql(revision_sql):
    return revision_sql(REVISION, "upgrade")


@pytest.fixture(scope="module")
def downgrade_sql(revision_sql):
    return revision_sql(REVISION, "downgrade")


@pytest.fixture(scope="module")
def schema_before(revision_sql):
    """The schema of the previous revision."""
    schema = apply_to_schema(revision_sql(INITIAL_REVISION, "upgrade"))
    return apply_to_schema(revision_sql(PREVIOUS_REVISION, "upgrade"), schema)


@pytest.fixture(scope="module")
def schema_after(schema_before, upgrade_sql):
    return apply_to_schema(upgrade_sql, schema_before)


@pytest.fixture(scope="module")
def entity_schema_then(entity_schema_at):
    """The schema of the entities at this revision (a later revision adds the lookup codes and the roles' user types
    and Active flag)."""
    return entity_schema_at(REVISION)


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
# Revision history
# ---------------------------------------------------------------------------

def test_revision_follows_the_account_active_revision(script):
    assert script.get_revision(REVISION).down_revision == PREVIOUS_REVISION


def test_revision_is_followed_by_one_revision(script):
    assert [revision.revision for revision in script.walk_revisions() if revision.down_revision == REVISION] == \
           [NEXT_REVISION]


def test_revision_identifiers_are_those_of_app_constants(revision_module):
    assert (revision_module.CUSTOMER_USER_TYPE_ID, revision_module.STAFF_USER_TYPE_ID) == \
           (AppConstants.CustomerUserTypeId, AppConstants.StaffUserTypeId)
    assert (revision_module.CUSTOMER_ROLE_ID, revision_module.STAFF_ROLE_ID) == \
           (AppConstants.CustomerRoleId, AppConstants.StaffRoleId)
    assert revision_module.STAFF_ROLE_IDS == (AppConstants.StaffRoleId, AppConstants.AdminRoleId,
                                              AppConstants.SuperAdminRoleId)


# ---------------------------------------------------------------------------
# upgrade(): schema
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("table_name", NEW_TABLES)
def test_upgrade_creates_the_new_table_as_the_entity_defines_it(schema_before, schema_after, entity_schema_then,
                                                               table_name):
    assert table_name not in schema_before
    assert schema_after[table_name] == entity_schema_then[table_name]
    assert len(schema_after[table_name]["triggers"]) == 1  # the UpdatedAt trigger of every table


@pytest.mark.parametrize("table_name", CHANGED_TABLES)
def test_upgrade_changes_the_table_as_the_entity_defines_it(schema_before, schema_after, entity_schema_then,
                                                           table_name):
    assert schema_before[table_name] != entity_schema_then[table_name]
    assert schema_after[table_name] == entity_schema_then[table_name]


def test_upgrade_changes_no_other_table(schema_before, schema_after):
    for table_name in set(schema_before) - set(CHANGED_TABLES):
        assert schema_after[table_name] == schema_before[table_name], table_name


def test_users_no_longer_hold_the_role(schema_before, schema_after):
    assert column_clause(schema_before, "Users", "RoleId") == "`RoleId` INTEGER NOT NULL"
    assert not [clause for clause in schema_after["Users"]["definition"] if "RoleId" in clause]
    assert not [index for index in schema_after["Users"]["indexes"] if "RoleId" in index]


def test_every_user_has_exactly_one_user_type_and_at_most_one_role(schema_after):
    assert column_clause(schema_after, "Users", "UserTypeId") == "`UserTypeId` INTEGER NOT NULL"
    assert "CONSTRAINT `fk_Users_UserTypeId_UserTypes` FOREIGN KEY(`UserTypeId`) REFERENCES `UserTypes` (`Id`) " \
           "ON DELETE RESTRICT" in schema_after["Users"]["definition"]
    assert "CONSTRAINT `uq_UserRoles_UserId` UNIQUE (`UserId`)" in schema_after["UserRoles"]["definition"]


@pytest.mark.parametrize("table_name, user_type_id", [("Staff", AppConstants.StaffUserTypeId),
                                                      ("Customers", AppConstants.CustomerUserTypeId)])
def test_existing_staff_and_customer_records_get_their_user_type(upgrade_sql, table_name, user_type_id):
    added = f"ALTER TABLE `{table_name}` ADD COLUMN `UserTypeId` INTEGER NOT NULL DEFAULT '{user_type_id}'"
    check = f"ALTER TABLE `{table_name}` ADD CONSTRAINT `ck_{table_name}_user_type_"

    assert added in upgrade_sql
    assert [statement for statement in upgrade_sql if statement.startswith(check)] == \
           [f"{check}{'staff' if table_name == 'Staff' else 'customer'}` CHECK (UserTypeId = {user_type_id})"]


def test_claims_belong_to_their_user_or_role(schema_after):
    assert "CONSTRAINT `fk_UserClaims_UserId_Users` FOREIGN KEY(`UserId`) REFERENCES `Users` (`Id`) " \
           "ON DELETE RESTRICT" in schema_after["UserClaims"]["definition"]
    assert "CONSTRAINT `fk_RoleClaims_RoleId_Roles` FOREIGN KEY(`RoleId`) REFERENCES `Roles` (`Id`) " \
           "ON DELETE RESTRICT" in schema_after["RoleClaims"]["definition"]


# ---------------------------------------------------------------------------
# upgrade(): order of the statements
# ---------------------------------------------------------------------------

def test_users_get_their_user_type_before_it_is_required_and_referenced(upgrade_sql):
    assert _position(upgrade_sql, "INSERT INTO `UserTypes`") < \
           _position(upgrade_sql, "UPDATE `Users` SET `UserTypeId`") < \
           _position(upgrade_sql, "MODIFY `UserTypeId` INTEGER NOT NULL") < \
           _position(upgrade_sql, "ADD CONSTRAINT `fk_Users_UserTypeId_UserTypes`")
    assert _position(upgrade_sql, "CREATE INDEX `ix_Users_UserTypeId`") < \
           _position(upgrade_sql, "ADD CONSTRAINT `fk_Users_UserTypeId_UserTypes`")


def test_roles_are_copied_before_the_role_column_is_dropped(upgrade_sql):
    assert _position(upgrade_sql, "CREATE TABLE `UserRoles`") < \
           _position(upgrade_sql, "INSERT INTO `UserRoles`") < \
           _position(upgrade_sql, "DROP FOREIGN KEY `fk_Users_RoleId_Roles`") < \
           _position(upgrade_sql, "DROP INDEX `ix_Users_RoleId`") < \
           _position(upgrade_sql, "DROP COLUMN `RoleId`")


@pytest.mark.parametrize("table_name", ["Staff", "Customers"])
def test_composite_foreign_key_is_added_once_its_keys_exist(upgrade_sql, table_name):
    foreign_key = _position(upgrade_sql, f"ADD CONSTRAINT `fk_{table_name}_UserId_UserTypeId_Users`")

    assert _position(upgrade_sql, "ADD CONSTRAINT `uq_Users_Id_UserTypeId`") < foreign_key
    assert _position(upgrade_sql, f"CREATE INDEX `ix_{table_name}_UserId_UserTypeId`") < foreign_key
    assert _position(upgrade_sql, f"ALTER TABLE `{table_name}` ADD COLUMN `UserTypeId`") < foreign_key


def test_offline_sql_is_only_the_migration(upgrade_sql):
    # The check for users with both records queries the database: it is left out of offline SQL.
    assert upgrade_sql[0].startswith("CREATE TABLE `UserTypes`")
    assert not [statement for statement in upgrade_sql if statement.startswith("SELECT")]


# ---------------------------------------------------------------------------
# upgrade(): data
# ---------------------------------------------------------------------------

def test_user_types_are_inserted_with_the_identifiers_and_names_of_the_seed(upgrade_sql):
    seeded = next(seed.rows for seed in LOOKUP_SEEDS if seed.model is UserType)
    values = ", ".join(f"({user_type_id}, '{row.name}')" for user_type_id, row in sorted(seeded.items()))

    assert f"INSERT INTO `UserTypes` (`Id`, `Name`) VALUES {values}" in upgrade_sql


@pytest.fixture
def database():
    """An in-memory SQLite database with the tables the data statements read and write, as they are when the
    statements run: Users still holds RoleId, UserTypeId is still empty."""
    connection = sqlite3.connect(":memory:")
    connection.create_function("UUID", 0, lambda: str(uuid.uuid1()))
    connection.executescript("""
        CREATE TABLE `UserTypes` (`Id` INTEGER PRIMARY KEY, `Name` TEXT NOT NULL UNIQUE);
        CREATE TABLE `Users` (`Id` TEXT PRIMARY KEY, `Email` TEXT NOT NULL UNIQUE, `RoleId` INTEGER,
                              `UserTypeId` INTEGER);
        CREATE TABLE `Staff` (`UserId` TEXT NOT NULL UNIQUE);
        CREATE TABLE `Customers` (`UserId` TEXT NOT NULL UNIQUE);
        CREATE TABLE `UserRoles` (`Id` TEXT PRIMARY KEY, `UserId` TEXT NOT NULL UNIQUE, `RoleId` INTEGER NOT NULL,
                                  `Active` BOOLEAN NOT NULL DEFAULT 1);
    """)
    yield connection
    connection.close()


# Existing users: email -> (RoleId, record).
EXISTING_USERS = {
    "staff@example.com": (AppConstants.StaffRoleId, "Staff"),
    "customer@example.com": (AppConstants.CustomerRoleId, "Customers"),
    "admin@example.com": (AppConstants.AdminRoleId, None),
    "super.admin@example.com": (AppConstants.SuperAdminRoleId, None),
    "staff.role@example.com": (AppConstants.StaffRoleId, None),
    "customer.role@example.com": (AppConstants.CustomerRoleId, None),
}
EXPECTED_USER_TYPES = {
    "staff@example.com": AppConstants.StaffUserTypeId,          # staff record
    "customer@example.com": AppConstants.CustomerUserTypeId,    # customer record
    "admin@example.com": AppConstants.StaffUserTypeId,          # no record: a staff role
    "super.admin@example.com": AppConstants.StaffUserTypeId,
    "staff.role@example.com": AppConstants.StaffUserTypeId,
    "customer.role@example.com": AppConstants.CustomerUserTypeId,
}


def _add_existing_users(database):
    for email, (role_id, record) in EXISTING_USERS.items():
        user_id = uuid.uuid4().hex
        database.execute("INSERT INTO `Users` (`Id`, `Email`, `RoleId`) VALUES (?, ?, ?)", (user_id, email, role_id))
        if record is not None:
            database.execute(f"INSERT INTO `{record}` (`UserId`) VALUES (?)", (user_id,))


def _run(database, statements):
    for statement in _data_statements(statements):
        database.execute(statement)


def test_existing_users_get_the_user_type_of_their_record_or_of_their_role(database, upgrade_sql):
    _add_existing_users(database)

    _run(database, upgrade_sql)

    assert dict(database.execute("SELECT `Email`, `UserTypeId` FROM `Users`")) == EXPECTED_USER_TYPES
    # none is left without a user type, so the column can be made required
    assert database.execute("SELECT COUNT(*) FROM `Users` WHERE `UserTypeId` IS NULL").fetchone() == (0,)


def test_every_existing_user_keeps_its_role_in_user_roles(database, upgrade_sql):
    _add_existing_users(database)

    _run(database, upgrade_sql)

    rows = database.execute("SELECT `Users`.`Email`, `UserRoles`.`RoleId`, `UserRoles`.`Id`, `UserRoles`.`Active` "
                            "FROM `UserRoles` JOIN `Users` ON `Users`.`Id` = `UserRoles`.`UserId`").fetchall()
    assert {email: role_id for email, role_id, _, _ in rows} == {email: role_id for email, (role_id, _)
                                                                 in EXISTING_USERS.items()}
    assert len(rows) == len(EXISTING_USERS)  # one role per user
    # GUID keys as the entities store them (CHAR(32): 32 lowercase hex digits), all different; roles active
    assert all(re.fullmatch(r"[0-9a-f]{32}", user_role_id) for _, _, user_role_id, _ in rows)
    assert len({user_role_id for _, _, user_role_id, _ in rows}) == len(rows)
    assert {active for *_, active in rows} == {1}


def test_downgrade_gives_every_user_its_role_back(database, upgrade_sql, downgrade_sql):
    _add_existing_users(database)
    _run(database, upgrade_sql)
    # After the upgrade: a staff member became an admin, and one user lost its role.
    database.execute("UPDATE `UserRoles` SET `RoleId` = ? WHERE `UserId` = (SELECT `Id` FROM `Users` WHERE `Email` = "
                     "'staff@example.com')", (AppConstants.AdminRoleId,))
    database.execute("DELETE FROM `UserRoles` WHERE `UserId` IN (SELECT `Id` FROM `Users` WHERE `Email` IN "
                     "('admin@example.com', 'customer@example.com'))")
    database.execute("UPDATE `Users` SET `RoleId` = NULL")  # the downgrade adds the column again

    _run(database, downgrade_sql)

    assert dict(database.execute("SELECT `Email`, `RoleId` FROM `Users`")) == {
        "staff@example.com": AppConstants.AdminRoleId,                 # the role it has now
        "customer@example.com": AppConstants.CustomerRoleId,           # no role: the role of its user type
        "admin@example.com": AppConstants.StaffRoleId,                 # no role: the role of its user type
        "super.admin@example.com": AppConstants.SuperAdminRoleId,
        "staff.role@example.com": AppConstants.StaffRoleId,
        "customer.role@example.com": AppConstants.CustomerRoleId,
    }


# ---------------------------------------------------------------------------
# upgrade(): users with both a staff and a customer record stop it
# ---------------------------------------------------------------------------

@pytest.fixture
def records_database():
    """A database (SQLite) with Staff and Customers rows: one user of each."""
    engine = create_engine("sqlite://")
    with engine.connect() as connection:
        connection.execute(text("CREATE TABLE `Staff` (`UserId` TEXT)"))
        connection.execute(text("CREATE TABLE `Customers` (`UserId` TEXT)"))
        connection.execute(text("INSERT INTO `Staff` VALUES ('staff-user')"))
        connection.execute(text("INSERT INTO `Customers` VALUES ('customer-user')"))
        yield connection
    engine.dispose()


def test_upgrade_stops_before_changing_anything_when_a_user_has_both_records(revision_module, records_database):
    records_database.execute(text("INSERT INTO `Customers` VALUES ('staff-user')"))

    with Operations.context(MigrationContext.configure(connection=records_database)):
        with pytest.raises(RuntimeError, match=r"1 user\(s\) have both a staff and a customer record"):
            revision_module.upgrade()

    assert sorted(inspect(records_database).get_table_names()) == ["Customers", "Staff"]


def test_check_lets_the_upgrade_go_on_when_no_user_has_both_records(revision_module, records_database):
    with Operations.context(MigrationContext.configure(connection=records_database)):
        assert revision_module._refuse_users_with_both_records() is None


# ---------------------------------------------------------------------------
# downgrade()
# ---------------------------------------------------------------------------

def test_downgrade_restores_the_schema_of_the_previous_revision(schema_before, schema_after, downgrade_sql):
    assert apply_to_schema(downgrade_sql, schema_after) == schema_before
    assert schema_after != schema_before


def test_downgrade_fills_the_role_column_before_requiring_it_and_dropping_user_roles(downgrade_sql):
    assert _position(downgrade_sql, "ALTER TABLE `Users` ADD COLUMN `RoleId` INTEGER") < \
           _position(downgrade_sql, "UPDATE `Users` SET `RoleId`") < \
           _position(downgrade_sql, "MODIFY `RoleId` INTEGER NOT NULL") < \
           _position(downgrade_sql, "DROP TABLE `UserRoles`")


def test_downgrade_drops_foreign_keys_before_the_keys_they_use(downgrade_sql):
    for table_name in ("Staff", "Customers"):
        assert _position(downgrade_sql, f"DROP FOREIGN KEY `fk_{table_name}_UserId_UserTypeId_Users`") < \
               _position(downgrade_sql, f"DROP INDEX `ix_{table_name}_UserId_UserTypeId`")
        assert _position(downgrade_sql, f"DROP FOREIGN KEY `fk_{table_name}_UserId_UserTypeId_Users`") < \
               _position(downgrade_sql, "DROP INDEX `uq_Users_Id_UserTypeId`")
    assert _position(downgrade_sql, "DROP FOREIGN KEY `fk_Users_UserTypeId_UserTypes`") < \
           _position(downgrade_sql, "DROP INDEX `ix_Users_UserTypeId`") < \
           _position(downgrade_sql, "DROP TABLE `UserTypes`")
