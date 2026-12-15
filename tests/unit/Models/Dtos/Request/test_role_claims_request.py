"""RoleClaimsRequest (Models/Dtos/Request/role_claims_request.py): several claims given to one role at once."""
import pytest

from Models.Dtos.Request.role_claims_request import RoleClaimsRequest


def test_valid_request_is_accepted(role_claims_payload):
    request = RoleClaimsRequest(**role_claims_payload)

    assert [(claim.claim_type, claim.claim_value) for claim in request.claims] == \
           [(claim["claim_type"], claim["claim_value"]) for claim in role_claims_payload["claims"]]


@pytest.mark.parametrize("field", ["role_id", "claims"])
def test_missing_field_is_rejected(role_claims_payload, field, omit, assert_rejected):
    assert_rejected(RoleClaimsRequest, omit(role_claims_payload, field), field, "missing")


def test_at_least_one_claim_is_required(role_claims_payload, assert_rejected):
    assert_rejected(RoleClaimsRequest, {**role_claims_payload, "claims": []}, "claims", "too_short")


def test_at_most_the_batch_size(assert_rejected, role_claims_payload):
    claims = [{"claim_type": "endpoint", "claim_value": f"GET /api/x{number}"} for number in range(101)]

    assert_rejected(RoleClaimsRequest, {**role_claims_payload, "claims": claims}, "claims", "too_long")


def test_same_claim_twice_is_rejected_after_normalisation(role_claims_payload, assert_rejected):
    claims = [{"claim_type": "endpoint", "claim_value": "GET /api/x"},
              {"claim_type": "Endpoint", "claim_value": "get /API/x/"}]

    error = assert_rejected(RoleClaimsRequest, {**role_claims_payload, "claims": claims}, "claims")

    assert "must not contain the same claim twice" in str(error)


def test_claims_are_normalised(role_claims_payload):
    request = RoleClaimsRequest(**{**role_claims_payload, "claims": [{"claim_type": "ENDPOINT", "claim_value": "put /API/x"}]})

    assert (request.claims[0].claim_type, request.claims[0].claim_value) == ("endpoint", "PUT /api/x")


@pytest.mark.parametrize("value", [0, -1, "3", None], ids=["zero", "negative", "text", "none"])
def test_invalid_role_id_is_rejected(role_claims_payload, value, assert_rejected):
    assert_rejected(RoleClaimsRequest, {**role_claims_payload, "role_id": value}, "role_id")
