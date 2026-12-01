import pytest

from Models.Dtos.Request.UserRequest import UserRequest
from tests.unit.Models.Dtos.Request.conftest import (CUSTOMER_ROLE_ID, CUSTOMER_USER_TYPE_ID, STAFF_ROLE_IDS,
                                                     STAFF_USER_TYPE_ID, USER_TYPE_WITHOUT_RULE)

REQUIRED_FIELDS = ["last_name", "first_name", "email", "user_type_id", "role_id", "password"]
NAME_FIELDS = ["last_name", "first_name"]
ROLE_RULE_ERROR = "role_id is not a role a user of this user type can have"


def test_valid_request_is_accepted(user_payload):
    request = UserRequest(**user_payload)

    assert request.model_dump() == user_payload


@pytest.mark.parametrize("field", REQUIRED_FIELDS)
def test_missing_required_field_is_rejected(user_payload, field, omit, assert_rejected):
    assert_rejected(UserRequest, omit(user_payload, field), field, "missing")


@pytest.mark.parametrize("field", NAME_FIELDS + ["email", "password"])
def test_blank_text_is_rejected(user_payload, field, blank_value, assert_rejected):
    assert_rejected(UserRequest, {**user_payload, field: blank_value}, field)


@pytest.mark.parametrize("field", NAME_FIELDS)
def test_valid_names_are_accepted_and_normalised(user_payload, field, valid_person_name):
    raw, expected = valid_person_name

    assert getattr(UserRequest(**{**user_payload, field: raw}), field) == expected


@pytest.mark.parametrize("field", NAME_FIELDS)
def test_invalid_names_are_rejected(user_payload, field, invalid_person_name, assert_rejected):
    assert_rejected(UserRequest, {**user_payload, field: invalid_person_name}, field)


def test_valid_email_is_trimmed_and_lowercased(user_payload, valid_email):
    raw, expected = valid_email

    assert UserRequest(**{**user_payload, "email": raw}).email == expected


def test_invalid_email_is_rejected(user_payload, invalid_email, assert_rejected):
    assert_rejected(UserRequest, {**user_payload, "email": invalid_email}, "email")


def test_valid_role_id_is_accepted(user_payload, valid_identifier):
    # Any role for a user type without a role rule: only the identifier itself is validated here.
    request = UserRequest(**{**user_payload, "user_type_id": USER_TYPE_WITHOUT_RULE, "role_id": valid_identifier})

    assert request.role_id == valid_identifier


def test_invalid_role_id_is_rejected(user_payload, invalid_identifier, assert_rejected):
    assert_rejected(UserRequest, {**user_payload, "role_id": invalid_identifier}, "role_id")


def test_valid_user_type_id_is_accepted(user_payload, valid_identifier):
    request = UserRequest(**{**user_payload, "user_type_id": valid_identifier})

    assert request.user_type_id == valid_identifier


def test_invalid_user_type_id_is_rejected(user_payload, invalid_identifier, assert_rejected):
    assert_rejected(UserRequest, {**user_payload, "user_type_id": invalid_identifier}, "user_type_id")


@pytest.mark.parametrize("user_type_id, role_id", [
    (CUSTOMER_USER_TYPE_ID, CUSTOMER_ROLE_ID),
    *((STAFF_USER_TYPE_ID, role_id) for role_id in STAFF_ROLE_IDS),
], ids=["customer", "staff", "admin", "super-admin"])
def test_role_that_fits_the_user_type_is_accepted(user_payload, user_type_id, role_id):
    request = UserRequest(**{**user_payload, "user_type_id": user_type_id, "role_id": role_id})

    assert (request.user_type_id, request.role_id) == (user_type_id, role_id)


@pytest.mark.parametrize("user_type_id, role_id", [
    *((CUSTOMER_USER_TYPE_ID, role_id) for role_id in STAFF_ROLE_IDS),
    (STAFF_USER_TYPE_ID, CUSTOMER_ROLE_ID),
], ids=["customer-as-staff", "customer-as-admin", "customer-as-super-admin", "staff-as-customer"])
def test_role_that_does_not_fit_the_user_type_is_rejected(user_payload, user_type_id, role_id, assert_rejected):
    error = assert_rejected(UserRequest, {**user_payload, "user_type_id": user_type_id, "role_id": role_id})

    assert ROLE_RULE_ERROR in str(error)


def test_valid_password_is_kept_verbatim(user_payload, valid_password):
    assert UserRequest(**{**user_payload, "password": valid_password}).password == valid_password


def test_invalid_password_is_rejected(user_payload, invalid_password, assert_rejected):
    assert_rejected(UserRequest, {**user_payload, "password": invalid_password}, "password")


def test_password_is_hidden_from_repr(user_payload):
    assert user_payload["password"] not in repr(UserRequest(**user_payload))
