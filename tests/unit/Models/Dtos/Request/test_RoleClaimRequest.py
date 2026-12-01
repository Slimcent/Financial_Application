import pytest

from Models.Dtos.Request.RoleClaimRequest import RoleClaimRequest
from tests.unit.Models.Dtos.Request.conftest import ADMIN_ROLE_ID

REQUIRED_FIELDS = ["role_id", "claim_type", "claim_value"]


def test_valid_request_is_accepted(role_claim_payload):
    request = RoleClaimRequest(**role_claim_payload)

    assert (request.role_id, request.claim_type, request.claim_value) == \
           (ADMIN_ROLE_ID, "endpoint", "DELETE /api/users")


@pytest.mark.parametrize("field", REQUIRED_FIELDS)
def test_missing_field_is_rejected(role_claim_payload, field, omit, assert_rejected):
    assert_rejected(RoleClaimRequest, omit(role_claim_payload, field), field, "missing")


def test_claim_type_and_value_are_trimmed(role_claim_payload):
    request = RoleClaimRequest(**{**role_claim_payload, "claim_type": " endpoint ", "claim_value": "  GET /api/x  "})

    assert (request.claim_type, request.claim_value) == ("endpoint", "GET /api/x")


@pytest.mark.parametrize("field", ["claim_type", "claim_value"])
def test_blank_claim_text_is_rejected(role_claim_payload, field, blank_value, assert_rejected):
    assert_rejected(RoleClaimRequest, {**role_claim_payload, field: blank_value}, field)


@pytest.mark.parametrize("field, maximum", [("claim_type", 100), ("claim_value", 255)])
def test_claim_length_limits(role_claim_payload, field, maximum, assert_rejected):
    assert getattr(RoleClaimRequest(**{**role_claim_payload, field: "x" * maximum}), field) == "x" * maximum
    assert_rejected(RoleClaimRequest, {**role_claim_payload, field: "x" * (maximum + 1)}, field, "string_too_long")


def test_valid_role_id_is_accepted(role_claim_payload, valid_identifier):
    assert RoleClaimRequest(**{**role_claim_payload, "role_id": valid_identifier}).role_id == valid_identifier


def test_invalid_role_id_is_rejected(role_claim_payload, invalid_identifier, assert_rejected):
    assert_rejected(RoleClaimRequest, {**role_claim_payload, "role_id": invalid_identifier}, "role_id")
