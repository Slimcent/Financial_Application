"""RolesCreateRequest (Models/Dtos/Request/roles_create_request.py): several roles created together."""
import pytest

from Models.Dtos.Request.roles_create_request import RolesCreateRequest


def test_valid_request_is_accepted(roles_create_payload):
    request = RolesCreateRequest(**roles_create_payload)

    assert [(role.code, role.name, role.user_type_id) for role in request.roles] == \
           [("BRANCH_MANAGER", "Branch Manager", 2), ("AUDITOR", "Auditor", 2)]


def test_roles_are_validated_as_role_create_requests(roles_create_payload, assert_rejected):
    roles = [*roles_create_payload["roles"], {"code": "2FA", "name": "Two", "user_type_id": 2}]

    with pytest.raises(ValueError) as exc_info:
        RolesCreateRequest(roles=roles)

    assert ("roles", 2, "code") in [error["loc"] for error in exc_info.value.errors()]


def test_at_least_one_role_is_required(assert_rejected):
    assert_rejected(RolesCreateRequest, {"roles": []}, "roles", "too_short")


def test_at_most_the_batch_size(assert_rejected):
    roles = [{"code": f"ROLE_{number}", "name": f"Role {number}", "user_type_id": 2} for number in range(101)]

    assert_rejected(RolesCreateRequest, {"roles": roles}, "roles", "too_long")


@pytest.mark.parametrize("second, message", [
    ({"code": "branch_manager", "name": "Other", "user_type_id": 2}, "the same code twice"),   # codes are upper-cased
    ({"code": "OTHER", "name": "BRANCH MANAGER", "user_type_id": 2}, "the same name twice"),  # names without case
], ids=["code", "name"])
def test_same_code_or_name_twice_is_rejected(role_create_payload, second, message, assert_rejected):
    error = assert_rejected(RolesCreateRequest, {"roles": [role_create_payload, second]})

    assert message in str(error)
