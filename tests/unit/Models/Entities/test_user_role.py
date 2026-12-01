"""UserRoles: mapping of Models/Entities/user_role.py."""
from Models.Entities import UserRole

COLUMNS = {
    "Id": ("CHAR(32)", False),
    "UserId": ("CHAR(32)", False),
    "RoleId": ("INTEGER", False),
    "Active": ("BOOL", False),
}
RELATIONSHIPS = {
    "user": ("User", "MANYTOONE", False, "user_role", frozenset({"UserRoles.UserId=Users.Id"})),
    "role": ("Role", "MANYTOONE", False, "user_roles", frozenset({"UserRoles.RoleId=Roles.Id"})),
}
FOREIGN_KEYS = {("UserId",): ("Users", ("Id",)), ("RoleId",): ("Roles", ("Id",))}


def test_table_name():
    assert UserRole.__tablename__ == "UserRoles"


def test_columns(column_definitions):
    assert column_definitions(UserRole) == COLUMNS


def test_relationships(relationship_definitions):
    assert relationship_definitions(UserRole) == RELATIONSHIPS


def test_foreign_keys(foreign_keys_of):
    assert foreign_keys_of(UserRole) == FOREIGN_KEYS


def test_one_role_per_user(unique_constraints_of, indexes_of, check_constraints_of):
    assert (unique_constraints_of(UserRole), indexes_of(UserRole), check_constraints_of(UserRole)) == \
           ({("UserId",)}, {("RoleId",)}, {})


def test_new_user_role_is_active_by_default():
    active = UserRole.__table__.c["Active"]

    assert active.default.arg is True
    assert active.server_default is not None
