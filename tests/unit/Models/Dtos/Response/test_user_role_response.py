"""UserRoleResponse (Models/Dtos/Response/user_role_response.py): the role of a user."""
import pytest

from Models.Dtos.Response.user_role_response import UserRoleResponse

REQUIRED_FIELDS = ["user_role_id", "user_id", "role_id", "active"]


def test_valid_response_is_accepted(user_role_response_payload):
    assert UserRoleResponse(**user_role_response_payload).model_dump() == user_role_response_payload


@pytest.mark.parametrize("field", REQUIRED_FIELDS)
def test_missing_required_field_is_rejected(user_role_response_payload, field, omit, assert_rejected):
    assert_rejected(UserRoleResponse, omit(user_role_response_payload, field), field, "missing")


def test_role_name_is_optional(user_role_response_payload, omit):
    assert UserRoleResponse(**omit(user_role_response_payload, "role_name")).role_name is None


@pytest.mark.parametrize("field", ["user_role_id", "user_id"])
def test_invalid_guid_is_rejected(user_role_response_payload, field, invalid_guid, assert_rejected):
    assert_rejected(UserRoleResponse, {**user_role_response_payload, field: invalid_guid}, field)


def test_invalid_role_id_is_rejected(user_role_response_payload, invalid_integer, assert_rejected):
    assert_rejected(UserRoleResponse, {**user_role_response_payload, "role_id": invalid_integer}, "role_id")


def test_identifiers_are_read_from_json_text(user_role_response_payload):
    response = UserRoleResponse(**user_role_response_payload)

    assert UserRoleResponse.model_validate_json(response.model_dump_json()) == response


@pytest.mark.parametrize("user, user_role, role", [("ada", "ada_role", "customer_role"),
                                                   ("dee", "dee_role", "admin_role")], ids=["customer", "admin"])
def test_user_role_entity_values_make_a_valid_response(entity_graph, user, user_role, role):
    user_role = getattr(entity_graph, user_role)

    response = UserRoleResponse(user_role_id=user_role.Id, user_id=user_role.UserId, role_id=user_role.RoleId,
                                role_name=user_role.role.Name, active=user_role.Active)

    assert (response.user_id, response.role_id, response.role_name) == \
           (getattr(entity_graph, user).Id, getattr(entity_graph, role).Id, getattr(entity_graph, role).Name)
