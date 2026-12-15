"""RolesUpdateRequest and RoleUpdateItemRequest (Models/Dtos/Request/roles_update_request.py): several roles renamed
together."""
import pytest

from Models.Dtos.Request.roles_update_request import RolesUpdateRequest, RoleUpdateItemRequest


def test_valid_request_is_accepted(roles_update_payload):
    request = RolesUpdateRequest(**roles_update_payload)

    assert [(role.role_id, role.name) for role in request.roles] == [(3, "Administrator"), (2, "Teller")]


@pytest.mark.parametrize("field", ["role_id", "name"])
def test_item_requires_the_role_and_its_new_name(role_update_item_payload, field, omit, assert_rejected):
    assert_rejected(RoleUpdateItemRequest, omit(role_update_item_payload, field), field, "missing")


@pytest.mark.parametrize("field, value", [("code", "ADMIN"), ("user_type_id", 1), ("active", False)])
def test_item_cannot_change_the_code_the_user_type_or_the_status(role_update_item_payload, field, value,
                                                                 assert_rejected):
    assert_rejected(RoleUpdateItemRequest, {**role_update_item_payload, field: value}, field, "extra_forbidden")


def test_name_is_trimmed(role_update_item_payload):
    assert RoleUpdateItemRequest(**{**role_update_item_payload, "name": "  Administrator "}).name == "Administrator"


def test_at_least_one_role_is_required(assert_rejected):
    assert_rejected(RolesUpdateRequest, {"roles": []}, "roles", "too_short")


def test_at_most_the_batch_size(assert_rejected):
    roles = [{"role_id": number, "name": f"Role {number}"} for number in range(1, 102)]

    assert_rejected(RolesUpdateRequest, {"roles": roles}, "roles", "too_long")


@pytest.mark.parametrize("second, message", [
    ({"role_id": 3, "name": "Other"}, "the same role twice"),
    ({"role_id": 4, "name": "administrator"}, "the same name twice"),
], ids=["role", "name"])
def test_same_role_or_name_twice_is_rejected(role_update_item_payload, second, message, assert_rejected):
    error = assert_rejected(RolesUpdateRequest, {"roles": [role_update_item_payload, second]})

    assert message in str(error)
