"""Roles (lookup): mapping of Models/Entities/Roles.py."""
from Models.Entities import Role

COLUMNS = {"Id": ("INTEGER", False), "Name": ("VARCHAR(100)", False)}
RELATIONSHIPS = {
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
           ({}, {("Name",)}, set(), {})
