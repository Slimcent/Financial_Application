import pytest

from Models.Dtos.Request.user_type_create_request import UserTypeCreateRequest

REQUIRED_FIELDS = ["code", "name"]


def test_valid_creation_request_is_accepted(user_type_create_payload):
    assert UserTypeCreateRequest(**user_type_create_payload).model_dump() == user_type_create_payload


@pytest.mark.parametrize("field", REQUIRED_FIELDS)
def test_missing_required_field_is_rejected(user_type_create_payload, field, omit, assert_rejected):
    assert_rejected(UserTypeCreateRequest, omit(user_type_create_payload, field), field, "missing")


# ---------------------------------------------------------------------------
# code: the row's stable identifier, given only when the row is created
# ---------------------------------------------------------------------------

def test_valid_code_is_accepted_and_normalised_to_upper_case(user_type_create_payload, valid_code):
    raw, expected = valid_code

    assert UserTypeCreateRequest(**{**user_type_create_payload, "code": raw}).code == expected


def test_invalid_code_is_rejected(user_type_create_payload, invalid_code, assert_rejected):
    assert_rejected(UserTypeCreateRequest, {**user_type_create_payload, "code": invalid_code}, "code")


def test_blank_code_is_rejected(user_type_create_payload, blank_value, assert_rejected):
    assert_rejected(UserTypeCreateRequest, {**user_type_create_payload, "code": blank_value}, "code")


# ---------------------------------------------------------------------------
# name
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    ("Partner", "Partner"),
    ("  Branch Partner ", "Branch Partner"),
    ("x" * 50, "x" * 50),
], ids=["simple", "trimmed", "max-length"])
def test_valid_name_is_accepted(user_type_create_payload, raw, expected):
    assert UserTypeCreateRequest(**{**user_type_create_payload, "name": raw}).name == expected


def test_blank_name_is_rejected(user_type_create_payload, blank_value, assert_rejected):
    assert_rejected(UserTypeCreateRequest, {**user_type_create_payload, "name": blank_value}, "name")


@pytest.mark.parametrize("value, error_type", [
    ("x" * 51, "string_too_long"),
    (5, "string_type"),
    (None, "string_type"),
], ids=["too-long", "int", "none"])
def test_invalid_name_is_rejected(user_type_create_payload, value, error_type, assert_rejected):
    assert_rejected(UserTypeCreateRequest, {**user_type_create_payload, "name": value}, "name", error_type)
