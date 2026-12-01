import uuid

import pytest

from Models.Dtos.Request.UserClaimRequest import UserClaimRequest
from tests.unit.Models.Dtos.Request.conftest import VALID_USER_ID

REQUIRED_FIELDS = ["user_id", "claim_type", "claim_value"]


def test_valid_request_is_accepted(user_claim_payload):
    request = UserClaimRequest(**user_claim_payload)

    assert (request.user_id, request.claim_type, request.claim_value) == \
           (uuid.UUID(VALID_USER_ID), "endpoint", "GET /api/accounts")


@pytest.mark.parametrize("field", REQUIRED_FIELDS)
def test_missing_field_is_rejected(user_claim_payload, field, omit, assert_rejected):
    assert_rejected(UserClaimRequest, omit(user_claim_payload, field), field, "missing")


def test_claim_type_and_value_are_trimmed(user_claim_payload):
    request = UserClaimRequest(**{**user_claim_payload, "claim_type": " endpoint ", "claim_value": "  GET /api/x  "})

    assert (request.claim_type, request.claim_value) == ("endpoint", "GET /api/x")


@pytest.mark.parametrize("field", ["claim_type", "claim_value"])
def test_blank_claim_text_is_rejected(user_claim_payload, field, blank_value, assert_rejected):
    assert_rejected(UserClaimRequest, {**user_claim_payload, field: blank_value}, field)


@pytest.mark.parametrize("field, maximum", [("claim_type", 100), ("claim_value", 255)])
def test_claim_length_limits(user_claim_payload, field, maximum, assert_rejected):
    assert getattr(UserClaimRequest(**{**user_claim_payload, field: "x" * maximum}), field) == "x" * maximum
    assert_rejected(UserClaimRequest, {**user_claim_payload, field: "x" * (maximum + 1)}, field, "string_too_long")


@pytest.mark.parametrize("value", ["not-a-guid", 12345, None], ids=["text", "int", "none"])
def test_invalid_user_id_is_rejected(user_claim_payload, value, assert_rejected):
    assert_rejected(UserClaimRequest, {**user_claim_payload, "user_id": value}, "user_id")
