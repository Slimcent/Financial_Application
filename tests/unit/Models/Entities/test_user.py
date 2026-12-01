"""Users: mapping of Models/Entities/user.py."""
from Models.Entities import User

COLUMNS = {
    "Id": ("CHAR(32)", False),
    "LastName": ("VARCHAR(100)", False),
    "FirstName": ("VARCHAR(100)", False),
    "Email": ("VARCHAR(255)", False),
    "UserTypeId": ("INTEGER", False),   # every user belongs to exactly one user type
    "Password": ("VARCHAR(255)", False),
    "Active": ("BOOL", False),
}
RELATIONSHIPS = {
    "user_type": ("UserType", "MANYTOONE", False, "users", frozenset({"Users.UserTypeId=UserTypes.Id"})),
    # one role per user (UserRoles.UserId is unique); the claims given to the user beyond its role
    "user_role": ("UserRole", "ONETOMANY", False, "user", frozenset({"Users.Id=UserRoles.UserId"})),
    "claims": ("UserClaim", "ONETOMANY", True, "user", frozenset({"Users.Id=UserClaims.UserId"})),
    # joined on UserId only, although Staff and Customers reference Users (Id, UserTypeId)
    "Staff": ("Staff", "ONETOMANY", False, "User", frozenset({"Users.Id=Staff.UserId"})),
    "customer": ("Customer", "ONETOMANY", False, "user", frozenset({"Users.Id=Customers.UserId"})),
    "accounts": ("Account", "ONETOMANY", True, "user", frozenset({"Users.Id=Accounts.UserId"})),
    "transactions": ("Transaction", "ONETOMANY", True, "user", frozenset({"Users.Id=Transactions.UserId"})),
    "sent_transactions": ("Transaction", "ONETOMANY", True, "sender", frozenset({"Users.Id=Transactions.SenderId"})),
}
FOREIGN_KEYS = {("UserTypeId",): ("UserTypes", ("Id",))}
UNIQUE_CONSTRAINTS = {
    ("Email",),
    ("Id", "UserTypeId"),   # target of the Staff / Customers (UserId, UserTypeId) foreign keys
}
INDEXES = {("UserTypeId",)}


def test_table_name():
    assert User.__tablename__ == "Users"


def test_columns(column_definitions):
    assert column_definitions(User) == COLUMNS


def test_the_role_is_not_a_column_of_users(column_definitions):
    # The role of a user is in UserRoles.
    assert "RoleId" not in column_definitions(User)


def test_relationships(relationship_definitions):
    assert relationship_definitions(User) == RELATIONSHIPS


def test_a_user_has_at_most_one_role_and_any_number_of_claims():
    mapper = User.__mapper__

    assert (mapper.relationships["user_role"].uselist, mapper.relationships["claims"].uselist) == (False, True)


def test_foreign_keys(foreign_keys_of):
    assert foreign_keys_of(User) == FOREIGN_KEYS


def test_unique_constraints_and_indexes(unique_constraints_of, indexes_of):
    assert (unique_constraints_of(User), indexes_of(User)) == (UNIQUE_CONSTRAINTS, INDEXES)


def test_no_check_constraints(check_constraints_of):
    assert check_constraints_of(User) == {}


def test_new_user_is_active_by_default():
    active = User.__table__.c["Active"]

    assert active.default.arg is True
    assert active.server_default is not None
