"""UserClaimResponse (Models/Dtos/Response/user_claim_response.py): a claim given to a user."""
import pytest

from Models.Dtos.Response.user_claim_response import UserClaimResponse

REQUIRED_FIELDS = ["claim_id", "user_id", "claim_type", "claim_value", "active"]


def test_valid_response_is_accepted(user_claim_response_payload):
    assert UserClaimResponse(**user_claim_response_payload).model_dump() == user_claim_response_payload


@pytest.mark.parametrize("field", REQUIRED_FIELDS)
def test_missing_required_field_is_rejected(user_claim_response_payload, field, omit, assert_rejected):
    assert_rejected(UserClaimResponse, omit(user_claim_response_payload, field), field, "missing")


@pytest.mark.parametrize("field", ["claim_id", "user_id"])
def test_invalid_guid_is_rejected(user_claim_response_payload, field, invalid_guid, assert_rejected):
    assert_rejected(UserClaimResponse, {**user_claim_response_payload, field: invalid_guid}, field)


@pytest.mark.parametrize("field", ["claim_type", "claim_value"])
def test_claim_text_must_be_text(user_claim_response_payload, field, invalid_text, assert_rejected):
    assert_rejected(UserClaimResponse, {**user_claim_response_payload, field: invalid_text}, field)


def test_round_trips_through_json(user_claim_response_payload):
    response = UserClaimResponse(**user_claim_response_payload)

    assert UserClaimResponse.model_validate_json(response.model_dump_json()) == response


def test_claim_entity_of_a_user_makes_a_valid_response(entity_graph):
    claim = entity_graph.ada_claim

    response = UserClaimResponse(claim_id=claim.Id, user_id=claim.UserId, claim_type=claim.ClaimType,
                                 claim_value=claim.ClaimValue, active=claim.Active)

    assert (response.user_id, response.claim_value) == (entity_graph.ada.Id, "GET /api/accounts")
    assert claim.user is entity_graph.ada
