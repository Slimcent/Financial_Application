"""UserRoleChangeRequest (Models/Dtos/Request/user_role_change_request.py): move a user from its role to another one.
A user is never left without a role, so the new role is required."""
import uuid

import pytest

from Models.Dtos.Request.user_role_change_request import UserRoleChangeRequest
from tests.unit.Models.Dtos.Request.conftest import ADMIN_ROLE_ID, STAFF_ROLE_ID, VALID_USER_ID

REQUIRED_FIELDS = ["user_id", "role_id", "new_role_id"]


def test_valid_request_is_accepted(user_role_change_payload):
    request = UserRoleChangeRequest(**user_role_change_payload)

    assert (request.user_id, request.role_id, request.new_role_id) == \
           (uuid.UUID(VALID_USER_ID), STAFF_ROLE_ID, ADMIN_ROLE_ID)


@pytest.mark.parametrize("field", REQUIRED_FIELDS)
def test_missing_field_is_rejected(user_role_change_payload, field, omit, assert_rejected):
    assert_rejected(UserRoleChangeRequest, omit(user_role_change_payload, field), field, "missing")


def test_role_cannot_be_taken_away_without_a_new_one(user_role_change_payload, omit, assert_rejected):
    assert_rejected(UserRoleChangeRequest, omit(user_role_change_payload, "new_role_id"), "new_role_id", "missing")
    assert_rejected(UserRoleChangeRequest, {**user_role_change_payload, "new_role_id": None}, "new_role_id")


def test_new_role_must_be_another_role(user_role_change_payload, assert_rejected):
    error = assert_rejected(UserRoleChangeRequest, {**user_role_change_payload, "new_role_id": STAFF_ROLE_ID})

    assert "new_role_id must be another role than role_id" in str(error)


@pytest.mark.parametrize("field", ["role_id", "new_role_id"])
def test_invalid_role_ids_are_rejected(user_role_change_payload, field, invalid_identifier, assert_rejected):
    assert_rejected(UserRoleChangeRequest, {**user_role_change_payload, field: invalid_identifier}, field)


@pytest.mark.parametrize("value", ["not-a-guid", 12345, None], ids=["text", "int", "none"])
def test_invalid_user_id_is_rejected(user_role_change_payload, value, assert_rejected):
    assert_rejected(UserRoleChangeRequest, {**user_role_change_payload, "user_id": value}, "user_id")
