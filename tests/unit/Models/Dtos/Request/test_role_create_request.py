import pytest

from Models.Dtos.Request.role_create_request import RoleCreateRequest

REQUIRED_FIELDS = ["code", "name", "user_type_id"]


def test_valid_creation_request_is_accepted(role_create_payload):
    assert RoleCreateRequest(**role_create_payload).model_dump() == role_create_payload


@pytest.mark.parametrize("field", REQUIRED_FIELDS)
def test_missing_required_field_is_rejected(role_create_payload, field, omit, assert_rejected):
    assert_rejected(RoleCreateRequest, omit(role_create_payload, field), field, "missing")


# ---------------------------------------------------------------------------
# code: the row's stable identifier, given only when the row is created
# ---------------------------------------------------------------------------

def test_valid_code_is_accepted_and_normalised_to_upper_case(role_create_payload, valid_code):
    raw, expected = valid_code

    assert RoleCreateRequest(**{**role_create_payload, "code": raw}).code == expected


def test_invalid_code_is_rejected(role_create_payload, invalid_code, assert_rejected):
    assert_rejected(RoleCreateRequest, {**role_create_payload, "code": invalid_code}, "code")


def test_blank_code_is_rejected(role_create_payload, blank_value, assert_rejected):
    assert_rejected(RoleCreateRequest, {**role_create_payload, "code": blank_value}, "code")


# ---------------------------------------------------------------------------
# name
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    ("Branch Manager", "Branch Manager"),
    ("  Branch Manager ", "Branch Manager"),
    ("x" * 100, "x" * 100),
], ids=["simple", "trimmed", "max-length"])
def test_valid_name_is_accepted(role_create_payload, raw, expected):
    assert RoleCreateRequest(**{**role_create_payload, "name": raw}).name == expected


def test_blank_name_is_rejected(role_create_payload, blank_value, assert_rejected):
    assert_rejected(RoleCreateRequest, {**role_create_payload, "name": blank_value}, "name")


@pytest.mark.parametrize("value, error_type", [
    ("x" * 101, "string_too_long"),
    (5, "string_type"),
    (None, "string_type"),
], ids=["too-long", "int", "none"])
def test_invalid_name_is_rejected(role_create_payload, value, error_type, assert_rejected):
    assert_rejected(RoleCreateRequest, {**role_create_payload, "name": value}, "name", error_type)


# ---------------------------------------------------------------------------
# user_type_id: the user type whose users can have the role
# ---------------------------------------------------------------------------

def test_valid_user_type_id_is_accepted(role_create_payload, valid_identifier):
    assert RoleCreateRequest(**{**role_create_payload, "user_type_id": valid_identifier}).user_type_id == \
        valid_identifier


def test_invalid_user_type_id_is_rejected(role_create_payload, invalid_identifier, assert_rejected):
    assert_rejected(RoleCreateRequest, {**role_create_payload, "user_type_id": invalid_identifier}, "user_type_id")


def test_active_flag_is_not_part_of_the_request(role_create_payload, assert_rejected):
    # A new role is active; activating and deactivating roles are operations of their own.
    assert_rejected(RoleCreateRequest, {**role_create_payload, "active": False}, "active", "extra_forbidden")
