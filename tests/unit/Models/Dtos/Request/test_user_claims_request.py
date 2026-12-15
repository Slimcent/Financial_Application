"""UserClaimsRequest (Models/Dtos/Request/user_claims_request.py): several claims given to one user at once."""
import pytest

from Models.Dtos.Request.user_claims_request import UserClaimsRequest


def test_valid_request_is_accepted(user_claims_payload):
    request = UserClaimsRequest(**user_claims_payload)

    assert [(claim.claim_type, claim.claim_value) for claim in request.claims] == \
           [(claim["claim_type"], claim["claim_value"]) for claim in user_claims_payload["claims"]]


@pytest.mark.parametrize("field", ["user_id", "claims"])
def test_missing_field_is_rejected(user_claims_payload, field, omit, assert_rejected):
    assert_rejected(UserClaimsRequest, omit(user_claims_payload, field), field, "missing")


def test_at_least_one_claim_is_required(user_claims_payload, assert_rejected):
    assert_rejected(UserClaimsRequest, {**user_claims_payload, "claims": []}, "claims", "too_short")


def test_at_most_the_batch_size(assert_rejected, user_claims_payload):
    claims = [{"claim_type": "endpoint", "claim_value": f"GET /api/x{number}"} for number in range(101)]

    assert_rejected(UserClaimsRequest, {**user_claims_payload, "claims": claims}, "claims", "too_long")


def test_same_claim_twice_is_rejected_after_normalisation(user_claims_payload, assert_rejected):
    claims = [{"claim_type": "endpoint", "claim_value": "GET /api/x"},
              {"claim_type": "Endpoint", "claim_value": "get /API/x/"}]

    error = assert_rejected(UserClaimsRequest, {**user_claims_payload, "claims": claims}, "claims")

    assert "must not contain the same claim twice" in str(error)


def test_claims_are_normalised(user_claims_payload):
    request = UserClaimsRequest(**{**user_claims_payload, "claims": [{"claim_type": "ENDPOINT", "claim_value": "put /API/x"}]})

    assert (request.claims[0].claim_type, request.claims[0].claim_value) == ("endpoint", "PUT /api/x")


@pytest.mark.parametrize("value", ["not-a-guid", 12345, None], ids=["text", "int", "none"])
def test_invalid_user_id_is_rejected(user_claims_payload, value, assert_rejected):
    assert_rejected(UserClaimsRequest, {**user_claims_payload, "user_id": value}, "user_id")
