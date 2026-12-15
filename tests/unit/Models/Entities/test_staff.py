"""Staff: mapping of Models/Entities/staff.py."""
from Models.Constants.app_constants import AppConstants
from Models.Entities import Staff

COLUMNS = {
    "Id": ("CHAR(32)", False),
    "UserId": ("CHAR(32)", False),
    "UserTypeId": ("INTEGER", False),   # always the staff user type
    "Position": ("VARCHAR(100)", False),
}
# joined on UserId only, although Staff also references Users (Id, UserTypeId)
RELATIONSHIPS = {"user": ("User", "MANYTOONE", False, "staff", frozenset({"Staff.UserId=Users.Id"}))}
FOREIGN_KEYS = {
    ("UserId",): ("Users", ("Id",)),
    ("UserId", "UserTypeId"): ("Users", ("Id", "UserTypeId")),   # the user is of the staff user type
}


def test_table_name():
    assert Staff.__tablename__ == "Staff"


def test_columns(column_definitions):
    assert column_definitions(Staff) == COLUMNS


def test_relationships(relationship_definitions):
    assert relationship_definitions(Staff) == RELATIONSHIPS


def test_foreign_keys(foreign_keys_of):
    assert foreign_keys_of(Staff) == FOREIGN_KEYS


def test_one_staff_record_per_user(unique_constraints_of, indexes_of):
    assert (unique_constraints_of(Staff), indexes_of(Staff)) == ({("UserId",)}, {("UserId", "UserTypeId")})


def test_user_type_is_always_the_staff_user_type(check_constraints_of):
    user_type = Staff.__table__.c["UserTypeId"]

    assert check_constraints_of(Staff) == {"ck_Staff_user_type_staff": f"UserTypeId = {AppConstants.StaffUserTypeId}"}
    assert user_type.default.arg == AppConstants.StaffUserTypeId
    assert user_type.server_default.arg == str(AppConstants.StaffUserTypeId)
