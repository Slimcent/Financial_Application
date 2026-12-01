import pytest

from Models.Dtos.Request.StaffCreateRequest import StaffCreateRequest
from tests.unit.Models.Dtos.Request.conftest import (CUSTOMER_ROLE_ID, CUSTOMER_USER_TYPE_ID, STAFF_ROLE_IDS,
                                                     STAFF_USER_TYPE_ID, USER_TYPE_WITHOUT_RULE)

REQUIRED_FIELDS = ["last_name", "first_name", "email", "position", "user_type_id", "role_id", "password"]
NAME_FIELDS = ["last_name", "first_name"]


def test_valid_creation_request_is_accepted(staff_create_payload):
    assert StaffCreateRequest(**staff_create_payload).model_dump() == staff_create_payload


def test_position_is_trimmed(staff_create_payload):
    assert StaffCreateRequest(**{**staff_create_payload, "position": "  Branch Manager "}).position == "Branch Manager"


@pytest.mark.parametrize("field", REQUIRED_FIELDS)
def test_missing_required_field_is_rejected(staff_create_payload, field, omit, assert_rejected):
    assert_rejected(StaffCreateRequest, omit(staff_create_payload, field), field, "missing")


def test_password_cannot_be_null(staff_create_payload, assert_rejected):
    assert_rejected(StaffCreateRequest, {**staff_create_payload, "password": None}, "password")


@pytest.mark.parametrize("field", NAME_FIELDS + ["email", "position", "password"])
def test_blank_text_is_rejected(staff_create_payload, field, blank_value, assert_rejected):
    assert_rejected(StaffCreateRequest, {**staff_create_payload, field: blank_value}, field)


@pytest.mark.parametrize("field", NAME_FIELDS)
def test_invalid_names_are_rejected(staff_create_payload, field, invalid_person_name, assert_rejected):
    assert_rejected(StaffCreateRequest, {**staff_create_payload, field: invalid_person_name}, field)


def test_invalid_email_is_rejected(staff_create_payload, invalid_email, assert_rejected):
    assert_rejected(StaffCreateRequest, {**staff_create_payload, "email": invalid_email}, "email")


def test_position_length_limit(staff_create_payload, assert_rejected):
    assert StaffCreateRequest(**{**staff_create_payload, "position": "x" * 100}).position == "x" * 100
    assert_rejected(StaffCreateRequest, {**staff_create_payload, "position": "x" * 101}, "position", "string_too_long")


def test_valid_password_is_accepted(staff_create_payload, valid_password):
    assert StaffCreateRequest(**{**staff_create_payload, "password": valid_password}).password == valid_password


def test_invalid_password_is_rejected(staff_create_payload, invalid_password, assert_rejected):
    assert_rejected(StaffCreateRequest, {**staff_create_payload, "password": invalid_password}, "password")


def test_password_is_hidden_from_repr(staff_create_payload):
    assert staff_create_payload["password"] not in repr(StaffCreateRequest(**staff_create_payload))


@pytest.mark.parametrize("role_id", STAFF_ROLE_IDS, ids=["staff", "admin", "super-admin"])
def test_staff_user_type_with_a_staff_role_is_accepted(staff_create_payload, role_id):
    request = StaffCreateRequest(**{**staff_create_payload, "role_id": role_id})

    assert (request.user_type_id, request.role_id) == (STAFF_USER_TYPE_ID, role_id)


def test_customer_role_is_rejected(staff_create_payload, assert_rejected):
    error = assert_rejected(StaffCreateRequest, {**staff_create_payload, "role_id": CUSTOMER_ROLE_ID})

    assert "role_id is not a role a user of this user type can have" in str(error)


@pytest.mark.parametrize("user_type_id", [CUSTOMER_USER_TYPE_ID, USER_TYPE_WITHOUT_RULE],
                         ids=["customer-user-type", "other-user-type"])
def test_user_type_other_than_staff_is_rejected(staff_create_payload, user_type_id, assert_rejected):
    error = assert_rejected(StaffCreateRequest, {**staff_create_payload, "user_type_id": user_type_id})

    assert "user_type_id is not the user type this request creates" in str(error)


@pytest.mark.parametrize("field", ["user_type_id", "role_id"])
def test_invalid_user_type_and_role_ids_are_rejected(staff_create_payload, field, invalid_identifier,
                                                     assert_rejected):
    assert_rejected(StaffCreateRequest, {**staff_create_payload, field: invalid_identifier}, field)
