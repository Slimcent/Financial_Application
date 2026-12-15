import pytest

from Models.Dtos.Request.customer_create_request import CustomerCreateRequest
from tests.unit.Models.Dtos.Request.conftest import CUSTOMER_USER_TYPE_ID

REQUIRED_FIELDS = ["last_name", "first_name", "email", "address", "account_type_id", "role_id", "password"]
NAME_FIELDS = ["last_name", "first_name"]


def test_valid_creation_request_is_accepted(customer_create_payload):
    assert CustomerCreateRequest(**customer_create_payload).model_dump() == customer_create_payload


def test_text_fields_are_normalised(customer_create_payload):
    request = CustomerCreateRequest(**{**customer_create_payload, "first_name": " Jane ", "email": " Example@Example.COM ",
                                 "address": "  1 Main Street  "})

    assert (request.first_name, request.email, request.address) == ("Jane", "example@example.com", "1 Main Street")


@pytest.mark.parametrize("field", REQUIRED_FIELDS)
def test_missing_required_field_is_rejected(customer_create_payload, field, omit, assert_rejected):
    assert_rejected(CustomerCreateRequest, omit(customer_create_payload, field), field, "missing")


@pytest.mark.parametrize("field", ["account_type_id", "password"])
def test_creation_fields_cannot_be_null(customer_create_payload, field, assert_rejected):
    assert_rejected(CustomerCreateRequest, {**customer_create_payload, field: None}, field)


@pytest.mark.parametrize("field", NAME_FIELDS + ["email", "address", "password"])
def test_blank_text_is_rejected(customer_create_payload, field, blank_value, assert_rejected):
    assert_rejected(CustomerCreateRequest, {**customer_create_payload, field: blank_value}, field)


@pytest.mark.parametrize("field", NAME_FIELDS)
def test_invalid_names_are_rejected(customer_create_payload, field, invalid_person_name, assert_rejected):
    assert_rejected(CustomerCreateRequest, {**customer_create_payload, field: invalid_person_name}, field)


def test_invalid_email_is_rejected(customer_create_payload, invalid_email, assert_rejected):
    assert_rejected(CustomerCreateRequest, {**customer_create_payload, "email": invalid_email}, "email")


def test_invalid_account_type_id_is_rejected(customer_create_payload, invalid_identifier, assert_rejected):
    assert_rejected(CustomerCreateRequest, {**customer_create_payload, "account_type_id": invalid_identifier}, "account_type_id")


def test_address_length_limit(customer_create_payload, assert_rejected):
    assert CustomerCreateRequest(**{**customer_create_payload, "address": "x" * 255}).address == "x" * 255
    assert_rejected(CustomerCreateRequest, {**customer_create_payload, "address": "x" * 256}, "address", "string_too_long")


def test_valid_password_is_accepted(customer_create_payload, valid_password):
    assert CustomerCreateRequest(**{**customer_create_payload, "password": valid_password}).password == valid_password


def test_invalid_password_is_rejected(customer_create_payload, invalid_password, assert_rejected):
    assert_rejected(CustomerCreateRequest, {**customer_create_payload, "password": invalid_password}, "password")


def test_password_is_hidden_from_repr(customer_create_payload):
    assert customer_create_payload["password"] not in repr(CustomerCreateRequest(**customer_create_payload))


def test_user_type_is_not_part_of_the_request(customer_create_payload, assert_rejected):
    # A customer is always of the customer user type: the customer service sets it.
    assert "user_type_id" not in CustomerCreateRequest.model_fields
    assert_rejected(CustomerCreateRequest, {**customer_create_payload, "user_type_id": CUSTOMER_USER_TYPE_ID},
                    "user_type_id", "extra_forbidden")


def test_role_comes_from_the_request(customer_create_payload, valid_identifier):
    # Any role of the customer user type (the customer role, or one added later); the service checks which.
    assert CustomerCreateRequest(**{**customer_create_payload, "role_id": valid_identifier}).role_id == \
        valid_identifier


def test_customer_cannot_be_created_without_a_role(customer_create_payload, omit, assert_rejected):
    assert_rejected(CustomerCreateRequest, omit(customer_create_payload, "role_id"), "role_id", "missing")


def test_invalid_role_id_is_rejected(customer_create_payload, invalid_identifier, assert_rejected):
    assert_rejected(CustomerCreateRequest, {**customer_create_payload, "role_id": invalid_identifier}, "role_id")
