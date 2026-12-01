"""UserClaims: mapping of Models/Entities/user_claim.py."""
from Models.Entities import UserClaim

COLUMNS = {
    "Id": ("CHAR(32)", False),
    "UserId": ("CHAR(32)", False),
    "ClaimType": ("VARCHAR(100)", False),
    "ClaimValue": ("VARCHAR(255)", False),
    "Active": ("BOOL", False),
}
RELATIONSHIPS = {"user": ("User", "MANYTOONE", False, "claims", frozenset({"UserClaims.UserId=Users.Id"}))}


def test_table_name():
    assert UserClaim.__tablename__ == "UserClaims"


def test_columns(column_definitions):
    assert column_definitions(UserClaim) == COLUMNS


def test_relationships(relationship_definitions):
    assert relationship_definitions(UserClaim) == RELATIONSHIPS


def test_a_claim_belongs_to_a_user(foreign_keys_of):
    assert foreign_keys_of(UserClaim) == {("UserId",): ("Users", ("Id",))}


def test_a_claim_is_given_to_a_user_once(unique_constraints_of, indexes_of, check_constraints_of):
    assert (unique_constraints_of(UserClaim), indexes_of(UserClaim), check_constraints_of(UserClaim)) == \
           ({("UserId", "ClaimType", "ClaimValue")}, set(), {})


def test_new_claim_is_active_by_default():
    active = UserClaim.__table__.c["Active"]

    assert active.default.arg is True
    assert active.server_default is not None
