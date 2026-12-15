"""Roles (lookup): mapping of Models/Entities/role.py."""
from Models.Entities import Role

COLUMNS = {
    "Id": ("INTEGER", False),
    "Code": ("VARCHAR(50)", False),       # stable identifier, never changed (the seeding recognises roles by it)
    "Name": ("VARCHAR(100)", False),
    "UserTypeId": ("INTEGER", False),     # the user type whose users can have the role
    "Active": ("BOOL", False),
}
RELATIONSHIPS = {
    "user_type": ("UserType", "MANYTOONE", False, "roles", frozenset({"Roles.UserTypeId=UserTypes.Id"})),
    # the users with the role (through UserRoles) and the claims of the role
    "user_roles": ("UserRole", "ONETOMANY", True, "role", frozenset({"Roles.Id=UserRoles.RoleId"})),
    "claims": ("RoleClaim", "ONETOMANY", True, "role", frozenset({"Roles.Id=RoleClaims.RoleId"})),
}


def test_table_name():
    assert Role.__tablename__ == "Roles"


def test_columns(column_definitions):
    assert column_definitions(Role) == COLUMNS


def test_relationships(relationship_definitions):
    assert relationship_definitions(Role) == RELATIONSHIPS


def test_constraints(foreign_keys_of, unique_constraints_of, indexes_of, check_constraints_of):
    assert (foreign_keys_of(Role), unique_constraints_of(Role), indexes_of(Role), check_constraints_of(Role)) == \
           ({("UserTypeId",): ("UserTypes", ("Id",))}, {("Code",), ("Name",), ("Id", "UserTypeId")},
            {("UserTypeId",)}, {})


def test_new_role_is_active_by_default():
    active = Role.__table__.c["Active"]

    assert active.default.arg is True
    assert active.server_default is not None
