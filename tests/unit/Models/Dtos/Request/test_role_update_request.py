import pytest

from Models.Dtos.Request.role_update_request import RoleUpdateRequest


@pytest.mark.parametrize("raw, expected", [
    ("Branch Manager", "Branch Manager"),
    ("  Branch Manager ", "Branch Manager"),
    ("x" * 100, "x" * 100),
], ids=["simple", "trimmed", "max-length"])
def test_valid_name_is_accepted(raw, expected):
    assert RoleUpdateRequest(name=raw).name == expected


def test_missing_name_is_rejected(assert_rejected):
    assert_rejected(RoleUpdateRequest, {}, "name", "missing")


def test_blank_name_is_rejected(blank_value, assert_rejected):
    assert_rejected(RoleUpdateRequest, {"name": blank_value}, "name")


@pytest.mark.parametrize("value, error_type", [
    ("x" * 101, "string_too_long"),
    (5, "string_type"),
    (None, "string_type"),
], ids=["too-long", "int", "none"])
def test_invalid_name_is_rejected(value, error_type, assert_rejected):
    assert_rejected(RoleUpdateRequest, {"name": value}, "name", error_type)


@pytest.mark.parametrize("field, value", [("code", "BRANCH_MANAGER"), ("user_type_id", 2)])
def test_fields_that_never_change_are_not_part_of_the_request(role_update_payload, field, value, assert_rejected):
    # The code and the user type of a role are set when the row is created and never changed afterwards.
    assert field not in RoleUpdateRequest.model_fields
    assert_rejected(RoleUpdateRequest, {**role_update_payload, field: value}, field, "extra_forbidden")
