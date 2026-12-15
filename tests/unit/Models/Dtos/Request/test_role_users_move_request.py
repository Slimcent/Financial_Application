"""RoleUsersMoveRequest (Models/Dtos/Request/role_users_move_request.py): move every user of a role to another role."""
import pytest

from Models.Dtos.Request.role_users_move_request import RoleUsersMoveRequest
from tests.unit.Models.Dtos.Request.conftest import ADMIN_ROLE_ID, STAFF_ROLE_ID


def test_valid_request_is_accepted(role_users_move_payload):
    request = RoleUsersMoveRequest(**role_users_move_payload)

    assert (request.role_id, request.new_role_id) == (STAFF_ROLE_ID, ADMIN_ROLE_ID)


@pytest.mark.parametrize("field", ["role_id", "new_role_id"])
def test_both_roles_are_required(role_users_move_payload, field, omit, assert_rejected):
    assert_rejected(RoleUsersMoveRequest, omit(role_users_move_payload, field), field, "missing")


def test_new_role_must_be_another_role(role_users_move_payload, assert_rejected):
    error = assert_rejected(RoleUsersMoveRequest, {**role_users_move_payload, "new_role_id": STAFF_ROLE_ID})

    assert "new_role_id must be another role than role_id" in str(error)


@pytest.mark.parametrize("field", ["role_id", "new_role_id"])
def test_invalid_role_ids_are_rejected(role_users_move_payload, field, invalid_identifier, assert_rejected):
    assert_rejected(RoleUsersMoveRequest, {**role_users_move_payload, field: invalid_identifier}, field)
