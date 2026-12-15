import pytest
from pydantic import ValidationError

from Models.Dtos.Request.staff_create_request import StaffCreateRequest
from tests.unit.Models.Dtos.Request.conftest import STAFF_USER_TYPE_ID

REQUIRED_FIELDS = ["last_name", "first_name", "email", "position", "role_id", "password"]
NAME_FIELDS = ["last_name", "first_name"]


def test_valid_creation_request_is_accepted(staff_create_payload):
    assert StaffCreateRequest(**staff_create_payload).model_dump() == {**staff_create_payload, "claims": []}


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


def test_valid_role_id_is_accepted(staff_create_payload, valid_identifier):
    # Whether the role belongs to the staff user type (Roles.UserTypeId) is checked by the service.
    assert StaffCreateRequest(**{**staff_create_payload, "role_id": valid_identifier}).role_id == valid_identifier


def test_invalid_role_id_is_rejected(staff_create_payload, invalid_identifier, assert_rejected):
    assert_rejected(StaffCreateRequest, {**staff_create_payload, "role_id": invalid_identifier}, "role_id")


def test_user_type_is_not_part_of_the_request(staff_create_payload, assert_rejected):
    # A staff member is always of the staff user type: the staff service sets it.
    assert "user_type_id" not in StaffCreateRequest.model_fields
    assert_rejected(StaffCreateRequest, {**staff_create_payload, "user_type_id": STAFF_USER_TYPE_ID}, "user_type_id",
                    "extra_forbidden")


# ---------------------------------------------------------------------------
# claims: the user's own claims, created with the user (optional)
# ---------------------------------------------------------------------------

def test_claims_are_optional_and_empty_by_default(staff_create_payload):
    assert StaffCreateRequest(**staff_create_payload).claims == []


def test_claims_are_normalised(staff_create_payload):
    request = StaffCreateRequest(**{**staff_create_payload, "claims": [{"claim_type": " Endpoint ", "claim_value": "get /API/x/"}]})

    assert [(claim.claim_type, claim.claim_value) for claim in request.claims] == [("endpoint", "GET /api/x")]


def test_same_claim_twice_is_rejected(staff_create_payload, assert_rejected):
    # Compared after normalisation: these are one claim.
    claims = [{"claim_type": "endpoint", "claim_value": "GET /api/x"},
              {"claim_type": "ENDPOINT", "claim_value": "get /api/X/"}]

    error = assert_rejected(StaffCreateRequest, {**staff_create_payload, "claims": claims}, "claims")

    assert "must not contain the same claim twice" in str(error)


@pytest.mark.parametrize("claim, field", [
    ({"claim_type": "endpoint"}, "claim_value"),
    ({"claim_type": "", "claim_value": "GET /api/x"}, "claim_type"),
    ({"claim_type": "endpoint", "claim_value": "x" * 256}, "claim_value"),
], ids=["missing-value", "blank-type", "value-too-long"])
def test_invalid_claim_is_rejected(staff_create_payload, claim, field):
    with pytest.raises(ValidationError) as exc_info:
        StaffCreateRequest(**{**staff_create_payload, "claims": [claim]})

    assert ("claims", 0, field) in [error["loc"] for error in exc_info.value.errors()]


def test_too_many_claims_are_rejected(staff_create_payload, assert_rejected):
    claims = [{"claim_type": "endpoint", "claim_value": f"GET /api/x{number}"} for number in range(101)]

    assert_rejected(StaffCreateRequest, {**staff_create_payload, "claims": claims}, "claims", "too_long")
