"""RoleClaims: mapping of Models/Entities/role_claim.py."""
from Models.Entities import RoleClaim

COLUMNS = {
    "Id": ("CHAR(32)", False),
    "RoleId": ("INTEGER", False),
    "ClaimType": ("VARCHAR(100)", False),
    "ClaimValue": ("VARCHAR(255)", False),
    "Active": ("BOOL", False),
}
RELATIONSHIPS = {"role": ("Role", "MANYTOONE", False, "claims", frozenset({"RoleClaims.RoleId=Roles.Id"}))}


def test_table_name():
    assert RoleClaim.__tablename__ == "RoleClaims"


def test_columns(column_definitions):
    assert column_definitions(RoleClaim) == COLUMNS


def test_relationships(relationship_definitions):
    assert relationship_definitions(RoleClaim) == RELATIONSHIPS


def test_a_claim_belongs_to_a_role(foreign_keys_of):
    assert foreign_keys_of(RoleClaim) == {("RoleId",): ("Roles", ("Id",))}


def test_a_claim_is_given_to_a_role_once(unique_constraints_of, indexes_of, check_constraints_of):
    assert (unique_constraints_of(RoleClaim), indexes_of(RoleClaim), check_constraints_of(RoleClaim)) == \
           ({("RoleId", "ClaimType", "ClaimValue")}, set(), {})


def test_new_claim_is_active_by_default():
    active = RoleClaim.__table__.c["Active"]

    assert active.default.arg is True
    assert active.server_default is not None
