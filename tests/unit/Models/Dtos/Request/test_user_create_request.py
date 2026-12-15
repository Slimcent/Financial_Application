import pytest
from pydantic import ValidationError

from Models.Dtos.Request.user_create_request import UserCreateRequest
from tests.unit.Models.Dtos.Request.conftest import (ADMIN_ROLE_ID, CUSTOMER_ROLE_ID, CUSTOMER_USER_TYPE_ID,
                                                     STAFF_USER_TYPE_ID)

REQUIRED_FIELDS = ["last_name", "first_name", "email", "user_type_id", "role_id", "password"]
NAME_FIELDS = ["last_name", "first_name"]


def test_valid_request_is_accepted(user_create_payload):
    request = UserCreateRequest(**user_create_payload)

    assert request.model_dump() == {**user_create_payload, "claims": []}


@pytest.mark.parametrize("field", REQUIRED_FIELDS)
def test_missing_required_field_is_rejected(user_create_payload, field, omit, assert_rejected):
    assert_rejected(UserCreateRequest, omit(user_create_payload, field), field, "missing")


@pytest.mark.parametrize("field", NAME_FIELDS + ["email", "password"])
def test_blank_text_is_rejected(user_create_payload, field, blank_value, assert_rejected):
    assert_rejected(UserCreateRequest, {**user_create_payload, field: blank_value}, field)


@pytest.mark.parametrize("field", NAME_FIELDS)
def test_valid_names_are_accepted_and_normalised(user_create_payload, field, valid_person_name):
    raw, expected = valid_person_name

    assert getattr(UserCreateRequest(**{**user_create_payload, field: raw}), field) == expected


@pytest.mark.parametrize("field", NAME_FIELDS)
def test_invalid_names_are_rejected(user_create_payload, field, invalid_person_name, assert_rejected):
    assert_rejected(UserCreateRequest, {**user_create_payload, field: invalid_person_name}, field)


def test_valid_email_is_trimmed_and_lowercased(user_create_payload, valid_email):
    raw, expected = valid_email

    assert UserCreateRequest(**{**user_create_payload, "email": raw}).email == expected


def test_invalid_email_is_rejected(user_create_payload, invalid_email, assert_rejected):
    assert_rejected(UserCreateRequest, {**user_create_payload, "email": invalid_email}, "email")


def test_valid_role_id_is_accepted(user_create_payload, valid_identifier):
    request = UserCreateRequest(**{**user_create_payload, "role_id": valid_identifier})

    assert request.role_id == valid_identifier


def test_invalid_role_id_is_rejected(user_create_payload, invalid_identifier, assert_rejected):
    assert_rejected(UserCreateRequest, {**user_create_payload, "role_id": invalid_identifier}, "role_id")


def test_valid_user_type_id_is_accepted(user_create_payload, valid_identifier):
    request = UserCreateRequest(**{**user_create_payload, "user_type_id": valid_identifier})

    assert request.user_type_id == valid_identifier


def test_invalid_user_type_id_is_rejected(user_create_payload, invalid_identifier, assert_rejected):
    assert_rejected(UserCreateRequest, {**user_create_payload, "user_type_id": invalid_identifier}, "user_type_id")


@pytest.mark.parametrize("user_type_id, role_id", [
    (CUSTOMER_USER_TYPE_ID, CUSTOMER_ROLE_ID),
    (CUSTOMER_USER_TYPE_ID, ADMIN_ROLE_ID),
    (STAFF_USER_TYPE_ID, CUSTOMER_ROLE_ID),
    (STAFF_USER_TYPE_ID, 99),
], ids=["customer", "customer-with-admin-role", "staff-with-customer-role", "role-added-later"])
def test_any_user_type_and_role_identifiers_are_accepted(user_create_payload, user_type_id, role_id):
    # Which roles belong to which user type is data (Roles.UserTypeId): the user service checks it, not the request.
    request = UserCreateRequest(**{**user_create_payload, "user_type_id": user_type_id, "role_id": role_id})

    assert (request.user_type_id, request.role_id) == (user_type_id, role_id)


def test_valid_password_is_kept_verbatim(user_create_payload, valid_password):
    assert UserCreateRequest(**{**user_create_payload, "password": valid_password}).password == valid_password


def test_invalid_password_is_rejected(user_create_payload, invalid_password, assert_rejected):
    assert_rejected(UserCreateRequest, {**user_create_payload, "password": invalid_password}, "password")


def test_password_is_hidden_from_repr(user_create_payload):
    assert user_create_payload["password"] not in repr(UserCreateRequest(**user_create_payload))


# ---------------------------------------------------------------------------
# claims: the user's own claims, created with the user (optional)
# ---------------------------------------------------------------------------

def test_claims_are_optional_and_empty_by_default(user_create_payload):
    assert UserCreateRequest(**user_create_payload).claims == []


def test_claims_are_normalised(user_create_payload):
    request = UserCreateRequest(**{**user_create_payload, "claims": [{"claim_type": " Endpoint ", "claim_value": "get /API/x/"}]})

    assert [(claim.claim_type, claim.claim_value) for claim in request.claims] == [("endpoint", "GET /api/x")]


def test_same_claim_twice_is_rejected(user_create_payload, assert_rejected):
    # Compared after normalisation: these are one claim.
    claims = [{"claim_type": "endpoint", "claim_value": "GET /api/x"},
              {"claim_type": "ENDPOINT", "claim_value": "get /api/X/"}]

    error = assert_rejected(UserCreateRequest, {**user_create_payload, "claims": claims}, "claims")

    assert "must not contain the same claim twice" in str(error)


@pytest.mark.parametrize("claim, field", [
    ({"claim_type": "endpoint"}, "claim_value"),
    ({"claim_type": "", "claim_value": "GET /api/x"}, "claim_type"),
    ({"claim_type": "endpoint", "claim_value": "x" * 256}, "claim_value"),
], ids=["missing-value", "blank-type", "value-too-long"])
def test_invalid_claim_is_rejected(user_create_payload, claim, field):
    with pytest.raises(ValidationError) as exc_info:
        UserCreateRequest(**{**user_create_payload, "claims": [claim]})

    assert ("claims", 0, field) in [error["loc"] for error in exc_info.value.errors()]


def test_too_many_claims_are_rejected(user_create_payload, assert_rejected):
    claims = [{"claim_type": "endpoint", "claim_value": f"GET /api/x{number}"} for number in range(101)]

    assert_rejected(UserCreateRequest, {**user_create_payload, "claims": claims}, "claims", "too_long")
