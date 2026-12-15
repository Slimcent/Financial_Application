"""UserTypes (lookup): mapping of Models/Entities/user_type.py."""
from Models.Entities import UserType

COLUMNS = {"Id": ("INTEGER", False), "Code": ("VARCHAR(50)", False), "Name": ("VARCHAR(50)", False),
           "Active": ("BOOL", False)}
RELATIONSHIPS = {
    "users": ("User", "ONETOMANY", True, "user_type", frozenset({"UserTypes.Id=Users.UserTypeId"})),
    # the roles users of the user type can have
    "roles": ("Role", "ONETOMANY", True, "user_type", frozenset({"UserTypes.Id=Roles.UserTypeId"})),
}


def test_table_name():
    assert UserType.__tablename__ == "UserTypes"


def test_columns(column_definitions):
    assert column_definitions(UserType) == COLUMNS


def test_relationships(relationship_definitions):
    assert relationship_definitions(UserType) == RELATIONSHIPS


def test_constraints(foreign_keys_of, unique_constraints_of, indexes_of, check_constraints_of):
    assert (foreign_keys_of(UserType), unique_constraints_of(UserType), indexes_of(UserType),
            check_constraints_of(UserType)) == ({}, {("Code",), ("Name",)}, set(), {})


def test_new_user_type_is_active_by_default():
    active = UserType.__table__.c["Active"]

    assert active.default.arg is True
    assert active.server_default is not None
