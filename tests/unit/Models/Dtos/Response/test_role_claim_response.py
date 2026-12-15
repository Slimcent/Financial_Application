"""RoleClaimResponse (Models/Dtos/Response/role_claim_response.py): a claim of a role."""
import pytest

from Models.Dtos.Response.role_claim_response import RoleClaimResponse

REQUIRED_FIELDS = ["claim_id", "role_id", "claim_type", "claim_value", "active"]


def test_valid_response_is_accepted(role_claim_response_payload):
    assert RoleClaimResponse(**role_claim_response_payload).model_dump() == role_claim_response_payload


@pytest.mark.parametrize("field", REQUIRED_FIELDS)
def test_missing_required_field_is_rejected(role_claim_response_payload, field, omit, assert_rejected):
    assert_rejected(RoleClaimResponse, omit(role_claim_response_payload, field), field, "missing")


def test_invalid_claim_id_is_rejected(role_claim_response_payload, invalid_guid, assert_rejected):
    assert_rejected(RoleClaimResponse, {**role_claim_response_payload, "claim_id": invalid_guid}, "claim_id")


def test_invalid_role_id_is_rejected(role_claim_response_payload, invalid_integer, assert_rejected):
    assert_rejected(RoleClaimResponse, {**role_claim_response_payload, "role_id": invalid_integer}, "role_id")


@pytest.mark.parametrize("field", ["claim_type", "claim_value"])
def test_claim_text_must_be_text(role_claim_response_payload, field, invalid_text, assert_rejected):
    assert_rejected(RoleClaimResponse, {**role_claim_response_payload, field: invalid_text}, field)


def test_round_trips_through_json(role_claim_response_payload):
    response = RoleClaimResponse(**role_claim_response_payload)

    assert RoleClaimResponse.model_validate_json(response.model_dump_json()) == response


def test_claim_entity_of_a_role_makes_a_valid_response(entity_graph):
    claim = entity_graph.admin_claim

    response = RoleClaimResponse(claim_id=claim.Id, role_id=claim.RoleId, claim_type=claim.ClaimType,
                                 claim_value=claim.ClaimValue, active=claim.Active)

    assert (response.role_id, response.claim_value) == (entity_graph.admin_role.Id, "DELETE /api/users")
    assert claim.role is entity_graph.admin_role
