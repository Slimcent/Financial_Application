"""Customers: mapping of Models/Entities/customer.py."""
from Models.Constants.app_constants import AppConstants
from Models.Entities import Customer

COLUMNS = {
    "Id": ("CHAR(32)", False),
    "UserId": ("CHAR(32)", False),
    "UserTypeId": ("INTEGER", False),   # always the customer user type
    "Address": ("VARCHAR(255)", True),
}
# joined on UserId only, although Customers also references Users (Id, UserTypeId)
RELATIONSHIPS = {"user": ("User", "MANYTOONE", False, "customer", frozenset({"Customers.UserId=Users.Id"}))}
FOREIGN_KEYS = {
    ("UserId",): ("Users", ("Id",)),
    ("UserId", "UserTypeId"): ("Users", ("Id", "UserTypeId")),   # the user is of the customer user type
}


def test_table_name():
    assert Customer.__tablename__ == "Customers"


def test_columns(column_definitions):
    assert column_definitions(Customer) == COLUMNS


def test_relationships(relationship_definitions):
    assert relationship_definitions(Customer) == RELATIONSHIPS


def test_foreign_keys(foreign_keys_of):
    assert foreign_keys_of(Customer) == FOREIGN_KEYS


def test_one_customer_record_per_user(unique_constraints_of, indexes_of):
    assert (unique_constraints_of(Customer), indexes_of(Customer)) == ({("UserId",)}, {("UserId", "UserTypeId")})


def test_user_type_is_always_the_customer_user_type(check_constraints_of):
    user_type = Customer.__table__.c["UserTypeId"]

    assert check_constraints_of(Customer) == \
           {"ck_Customers_user_type_customer": f"UserTypeId = {AppConstants.CustomerUserTypeId}"}
    assert user_type.default.arg == AppConstants.CustomerUserTypeId
    assert user_type.server_default.arg == str(AppConstants.CustomerUserTypeId)
